"""Run scheduled Moodle synchronization, reminders, and queued Web Push."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import logging
import sys
from threading import Event, Thread
from time import monotonic

from app.database import session_factory
from app.services import academic_jobs, browser_push, moodle
from app.services.academic_jobs import SyncResult
from scripts.process_academic_notifications import generate_due


log = logging.getLogger(__name__)
SYNC_POLL_SECONDS = 30
REMINDER_POLL_SECONDS = 60
PUSH_POLL_SECONDS = 15
SYNC_WORKERS = 4


def sync_due(factory, stop=None):
    outcomes = Counter()
    if moodle.token_cipher() is None:
        return outcomes
    with factory() as db:
        owners = academic_jobs.due_owners(db, limit=SYNC_WORKERS)

    def sync_one(owner):
        if stop is not None and stop.is_set():
            return SyncResult.SKIPPED
        try:
            with factory() as db:
                return academic_jobs.synchronize(db, owner, due_only=True)
        except Exception as error:
            log.error('Moodle sync job could not finish (%s).', type(error).__name__)
            return SyncResult.FAILED

    if owners:
        with ThreadPoolExecutor(max_workers=SYNC_WORKERS) as workers:
            outcomes.update(workers.map(sync_one, owners))
    if outcomes:
        log.info('Moodle jobs %s', ', '.join(f'{result}={count}' for result, count in sorted(outcomes.items())))
    return outcomes


def dispatch_due(factory):
    with factory() as db:
        bind = db.get_bind()
    sent = browser_push.dispatch(bind, limit=20)
    if sent:
        log.info('Web Push sent=%s', sent)
    return sent


def _repeat(stop, interval, operation):
    while not stop.is_set():
        start = monotonic()
        try:
            operation()
        except Exception as error:
            log.error('Academic job cycle failed (%s).', type(error).__name__)
        stop.wait(max(1, interval - (monotonic() - start)))


def watch(factory, stop):
    jobs = (
        (SYNC_POLL_SECONDS, lambda: sync_due(factory, stop)),
        (REMINDER_POLL_SECONDS, lambda: generate_due(factory)),
        (PUSH_POLL_SECONDS, lambda: dispatch_due(factory)),
    )
    threads = [Thread(target=_repeat, args=(stop, interval, run), daemon=True) for interval, run in jobs]
    for thread in threads:
        thread.start()
    try:
        stop.wait()
    except KeyboardInterrupt:
        stop.set()
    finally:
        for thread in threads:
            thread.join(timeout=3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--watch', action='store_true', help='Keep checking for due work until stopped.')
    parser.add_argument('--parent-pipe', action='store_true', help=argparse.SUPPRESS)
    options = parser.parse_args()
    if options.parent_pipe and not options.watch:
        parser.error('--parent-pipe requires --watch')
    logging.basicConfig(level=logging.INFO, format='%(message)s')
    factory = session_factory()
    if not options.watch:
        sync_due(factory)
        generate_due(factory)
        dispatch_due(factory)
        return
    stop = Event()
    if options.parent_pipe:
        def wait_for_parent():
            sys.stdin.buffer.read(1)
            stop.set()

        Thread(target=wait_for_parent, daemon=True).start()
    log.info('Academic worker started. Moodle interval: %s minutes.', int(academic_jobs.SYNC_INTERVAL.total_seconds() / 60))
    watch(factory, stop)


if __name__ == '__main__':
    main()
