# exDesktop plugins

Plugins for [exDesktop](https://github.com/metawka/exDesktop) 7.5.4.1 or newer. Open a `.plugin` file with exDesktop to install it.

- **User Utils**: adds Copy Profile as Markdown and Set Label to the profile menu. Copy Profile includes the account age, which the settings can also show in profiles, such as `~4 years (June 2022)`. With `~` it is an estimate from the id, which is often months off; without, Telegram itself told the month. It only does that for some people, mostly strangers who wrote to you first, and then also tells the country of their phone number. Tags people in groups with your own labels (Set Label… in the profile menu), their account type and their datacenter, such as `scammer · bot · DC4 AMS`.
- **Deep Links**: adds one Copy Link… entry to profiles, chats and messages. It lists the links that work there: by username, id or phone number, and for messages the sender, the topic, the source of a forward and the message by id. Copy All copies all of them, one per line. If there is only one, it is copied right away. Each link is also offered as a deeplink in its `tg://` form, such as `tg://privatepost?channel=1234567890&post=31` for `https://t.me/c/1234567890/31`. Also opens links to people by id, if they have a username or a visible phone number.
- **DM Media Spoiler**: reminds you to turn on Streamer Mode when OBS or a Linux screencast starts. It does not hide anything itself, because exDesktop lets plugins toggle Streamer Mode but not read whether it is on.
- **exDesktop Updater**: opens exDesktop's own update window from the main menu.
- **Telegram Status**: shows in a window from the main menu whether Telegram's datacenters are up, with their pings and last outages. Sending `.status` in a chat replaces it with the current status. This also happens when you schedule the command: the status is then sent right away, because exDesktop does not tell plugins that a message is scheduled.

Tests:

- `<exDesktop>/python/python.exe -X utf8 -B tests/run.py <exDesktop>/python/extera <folder with websocket-client>`
- Telegram Status: `<exDesktop>/python/python.exe -X utf8 -B tests/telegram_status.py <exDesktop>/python/extera`, with `--live` to also check the real sources.
