# BIRGE design system

Use the campus noticeboard baseline and the tokens in `frontend/style.css`.

| Role | Light | Dark |
| --- | --- | --- |
| Page / surface / soft | `#f6f7f4` / `#ffffff` / `#edf0ea` | `#191c19` / `#202420` / `#292f29` |
| Primary / secondary / muted text | `#202822` / `#505d54` / `#626e66` | `#edf1ea` / `#bbc5ba` / `#a1ada0` |
| Brand green / border | `#174f3b` / `#dce2db` | `#c5deb7` / `#3b443b` |
| Primary action fill / text | `#174f3b` / `#ffffff` | `#edf1ea` / `#202820` |
| Danger / focus | `#a33129` / `#43754b` | `#ffafa5` / `#d8f36a` |

Use semantic CSS variables in both themes. Reserve lime for accents and dark-mode focus. Pair status color with text or an icon.

- **Type.** Bundled Noto Sans with system fallbacks. Body 14px/1.5, supporting text 12px, headings 500, emphasis 600. Check Kazakh and Cyrillic wrapping.
- **Spacing.** Use a 4px rhythm, 8–12px between controls, 16–24px panel padding, and 24–32px between sections. Use 8px control and 16px card radii.
- **Components.** Reuse the shell, buttons, filters, forms, dialogs, toast and Lucide icons. Keep one primary action. Preserve labels, keyboard focus, dialog dismissal and reduced motion.
- **Responsive.** Breakpoints at 1200, 960, 760 and 540px. The sidebar becomes a drawer at 760px. Grids become single-column at 540px. Check mobile, drawer and desktop layouts in both themes. Aim for 44px touch targets.

| Feature | Apply the shared system |
| --- | --- |
| Dashboard | Lead with frequent campus actions. Use compact groups and clear hierarchy. |
| Dining and ordering | Keep dish name, price, availability and the next action visible. Reuse menu cards, filters and detail dialogs. |
| Moodle and deadlines | Scan by course, due date and status. Give overdue and upcoming items text labels. |
| Calendar | Use compact events and a list that works on narrow screens. Show the date and time clearly. |
| Notifications | Identify unread items with a label or indicator. Keep actions close to the associated item. |
| Authentication and profile | Use the shared form fields and error states. Label sign-in, registration and account actions directly. |

Use modest surfaces, campus or menu imagery, plain language and purposeful motion. Avoid decorative gradients, oversized cards and filler.
