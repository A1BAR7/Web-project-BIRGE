"""Refresh the local public SDU index without accessing Moodle."""
import argparse
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile
from time import sleep
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from dotenv import load_dotenv
import httpx

from app.services.gemini import EMBEDDING_MODEL, Gemini, GeminiUnavailable
from app.services.sdu_knowledge import ROOT, index_path, public_source


AGENT = 'BIRGE-SDU-Indexer'
ZONE = ZoneInfo('Asia/Almaty')
LIFE = 'https://life.sdu.edu.kz/ru'
SEEDS = (
    'https://sdu.edu.kz/',
    'https://sdu.edu.kz/admission-2/',
    'https://sdu.edu.kz/ru/admission/',
    'https://sdu.edu.kz/en/admission/',
    'https://sdu.edu.kz/en/about-us-3/',
    'https://sdu.edu.kz/ru/центр-обслуживания-студентов/',
    'https://sdu.edu.kz/ru/отдел-консультация/',
)
FOLLOW = re.compile(r'admission|facult|school|academic|calendar|contact|қабыл|мектеп|байланыс|школ|академ|контакт|правил', re.I)
REMOVE = 'script, style, noscript, nav, footer, header, form, iframe, aside, [role=navigation], [hidden]'


@dataclass(frozen=True)
class Page:
    url: str
    title: str
    content: str
    date: str | None = None
    place: str | None = None

    @property
    def source(self):
        return public_source(self.url)


def clean(text):
    return ' '.join(text.split())


def chunks(text, size=700, overlap=110):
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            cut = text.rfind(' ', start + size - 100, end)
            if cut > start:
                end = cut
        yield text[start:end].strip()
        if end == len(text):
            break
        next_start = text.find(' ', max(start + 1, end - overlap), end)
        start = next_start + 1 if next_start >= 0 else end - overlap


def canonical(base, href):
    parsed = urlsplit(urljoin(base, href))
    url = parsed._replace(query='', fragment='').geturl()
    if public_source(url) and not parsed.query and not re.search(
        r'(^|/)(login|auth|profile|dashboard|api)(/|$)|\.(pdf|docx?|zip|xlsx?)$', parsed.path, re.I,
    ):
        return url


def parse_university(url, html):
    soup = BeautifulSoup(html, 'html.parser')
    links = dict.fromkeys(
        link for anchor in soup.select('a[href]')
        if FOLLOW.search(anchor.get('href') + ' ' + anchor.get_text(' ', strip=True))
        and (link := canonical(url, anchor['href'])) and public_source(link) == 'SDU'
    )
    body = soup.select_one('main .entry-content, article .entry-content') or soup.select_one('main, article')
    meta_title = soup.select_one('meta[property="og:title"]')
    heading = soup.select_one('main h1, article h1') or soup.title or soup.find('h1')
    title = clean(meta_title.get('content', '')) if meta_title else ''
    if not body or not (title or heading):
        return None, list(links)
    for node in body.select(REMOVE):
        node.decompose()
    title = title or clean(heading.get_text(' ', strip=True))
    text = clean(body.get_text(' ', strip=True))
    return (Page(url, title, text) if title and len(text) >= 100 else None), list(links)


def parse_life(url, html):
    soup = BeautifulSoup(html, 'html.parser')
    linked = {}
    for anchor in soup.select('a[href]'):
        link = canonical(url, anchor['href'])
        match = re.fullmatch(r'/(?:ru|kk|kz|en)/events/(\d+)/?', urlsplit(link).path) if link else None
        if match and public_source(link) == 'SDU Life':
            linked[int(match[1])] = link
    # Next.js serves the public landing data as JSON-encoded Flight fragments.
    fragments = []
    decoder = json.JSONDecoder()
    for script in soup.find_all('script'):
        for match in re.finditer(r'self\.__next_f\.push\(\[1,\s*', script.string or ''):
            try:
                part, _ = decoder.raw_decode(script.string, match.end())
                if isinstance(part, str):
                    fragments.append(part)
            except ValueError:
                continue
    data = ''.join(fragments)
    events = {}
    cutoff = datetime.now(ZONE).date() - timedelta(days=45)
    for match in re.finditer(r'\{"id"\s*:\s*\d+\s*,\s*"title"\s*:', data):
        try:
            record, _ = decoder.raw_decode(data, match.start())
            link = linked.get(record['id'])
            starts = datetime.fromisoformat(record['date'])
            if starts.tzinfo is None:
                continue
            when = starts.astimezone(ZONE).date()
            title = clean(record['title'])
            place = flight_text(record.get('location')) or None
            description = clean(BeautifulSoup(flight_text(record.get('description')), 'html.parser').get_text(' '))
            if link and title and when >= cutoff:
                events[link] = Page(link, title, clean(f'{title}. {description}'), when.isoformat(), place)
        except (KeyError, TypeError, ValueError):
            continue
    for node in soup.select(REMOVE):
        node.decompose()
    club_list = ' '.join(anchor.get_text(' ', strip=True) for anchor in soup.select('a[href*="/clubs/"]'))
    sources = [Page(url, 'SDU Life — студенческие клубы', clean(club_list))] if len(club_list) > 40 else []
    # Include the club section without pushing unrelated event cards into club search.
    if not sources:
        heading = soup.find(string=re.compile(r'Студенческие клубы|Клубы студентов', re.I))
        if heading:
            section = heading.find_parent('section')
            if section:
                content = clean(section.get_text(' ', strip=True))
                if len(content) > 40:
                    sources.append(Page(url, 'SDU Life — студенческие клубы', content))
    return [*events.values(), *sources]


def flight_text(value):
    text = clean(value) if isinstance(value, str) else ''
    return '' if re.fullmatch(r'\$[A-Za-z0-9:_]+', text) else text


class Crawler:
    def __init__(self, client):
        self.client = client
        self.robots = {}

    def allowed(self, url):
        host = urlsplit(url).netloc
        if host not in self.robots:
            rules = RobotFileParser()
            response = self.client.get(f'https://{host}/robots.txt')
            if response.status_code not in (404, 410):
                response.raise_for_status()
                rules.parse(response.text.splitlines())
            else:
                rules.parse(['User-agent: *', 'Allow: /'])
            self.robots[host] = rules
        return self.robots[host].can_fetch(AGENT, url)

    def page(self, url):
        for _ in range(4):
            if not canonical(url, url) or not self.allowed(url):
                return None
            sleep(0.35)
            with self.client.stream('GET', url) as response:
                if response.is_redirect:
                    target = canonical(url, response.headers.get('location', ''))
                    if not target or public_source(target) != public_source(url):
                        return None
                    url = target
                    continue
                response.raise_for_status()
                if 'text/html' not in response.headers.get('content-type', ''):
                    return None
                buffer = bytearray()
                for block in response.iter_bytes():
                    buffer.extend(block)
                    if len(buffer) > 4_000_000:
                        return None
                return str(response.url), bytes(buffer)
        return None


def collect(client, limit):
    crawler = Crawler(client)
    visited, pages, queue = set(), {}, list(SEEDS)
    while queue and len(visited) < limit:
        url = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)
        try:
            result = crawler.page(url)
            if result:
                page, links = parse_university(*result)
                if page:
                    pages[page.url] = page
                queue.extend(links[:20])
        except httpx.HTTPError:
            print(f'Skipped unavailable public page: {url}')
    result = crawler.page(LIFE)
    life_pages = parse_life(*result) if result else []
    if not pages or not life_pages:
        raise ValueError('Both SDU and SDU Life must provide public content. The current index was preserved.')
    return [*pages.values(), *life_pages]


def reusable_vectors(path):
    if not path.is_file():
        return {}
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as connection:
            if connection.execute("SELECT value FROM meta WHERE key='embedding_model'").fetchone() == (EMBEDDING_MODEL,):
                return dict(connection.execute('SELECT digest, embedding FROM chunks'))
    except sqlite3.Error:
        pass
    return {}


def write_index(path, pages, gemini):
    records = []
    signatures = set()
    for page in pages:
        for content in chunks(clean(page.content)):
            text = ' '.join(part for part in (page.title, page.date, page.place, content) if part)
            digest = sha256(text.encode()).hexdigest()
            if (page.url, digest) not in signatures:
                signatures.add((page.url, digest))
                records.append((page, content, text, digest))
    vectors = reusable_vectors(path)
    missing = dict((digest, text) for _, _, text, digest in records if digest not in vectors)
    work = list(missing.items())
    for offset in range(0, len(work), 20):
        batch = work[offset:offset + 20]
        embeddings = gemini.embed([text for _, text in batch])
        vectors.update((digest, json.dumps(vector, separators=(',', ':')))
                       for (digest, _), vector in zip(batch, embeddings, strict=True))
        if offset + len(batch) == len(work) or (offset + len(batch)) % 100 == 0:
            print(f'Public embeddings ready: {offset + len(batch)}/{len(work)}', flush=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, suffix='.sqlite3', delete=False) as handle:
        temporary = Path(handle.name)
    try:
        with closing(sqlite3.connect(temporary)) as connection, connection:
            connection.executescript("""
                CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE chunks (
                    id INTEGER PRIMARY KEY, source TEXT NOT NULL, title TEXT NOT NULL, url TEXT NOT NULL,
                    date TEXT, place TEXT, content TEXT NOT NULL, digest TEXT NOT NULL, embedding TEXT NOT NULL
                );
            """)
            connection.execute('INSERT INTO meta VALUES (?, ?)', ('embedding_model', EMBEDDING_MODEL))
            connection.executemany(
                'INSERT INTO chunks (source, title, url, date, place, content, digest, embedding) VALUES (?,?,?,?,?,?,?,?)',
                ((page.source, page.title, page.url, page.date, page.place, content, digest, vectors[digest])
                 for page, content, _, digest in records),
            )
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return len(records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit', type=int, choices=range(7, 41), metavar='7-40', default=20,
                        help='Maximum number of SDU University pages to visit')
    parser.add_argument('--dry-run', action='store_true', help='Parse pages and report counts without using Gemini')
    args = parser.parse_args()
    load_dotenv(ROOT / '.env')
    try:
        with httpx.Client(timeout=15, follow_redirects=False, headers={'User-Agent': AGENT}) as client:
            pages = collect(client, args.limit)
        print(f"Public pages: {sum(page.source == 'SDU' for page in pages)} SDU, "
              f"{sum(page.source == 'SDU Life' for page in pages)} SDU Life.")
        if not args.dry_run:
            with Gemini(wait_for_quota=True) as gemini:
                print(f'Indexed {write_index(index_path(), pages, gemini)} public chunks.')
    except (ValueError, OSError, sqlite3.Error, httpx.HTTPError, GeminiUnavailable) as error:
        parser.exit(1, f'Public index refresh failed: {error}\n')


if __name__ == '__main__':
    main()
