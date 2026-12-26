# exDesktop plugins

Plugins for [exDesktop](https://github.com/metawka/exDesktop) 7.5.4.1 or newer. Open a `.plugin` file with exDesktop to install it.

- **User Utils**: adds Copy Link, which uses the id instead of the username, and Copy Profile as Markdown to the profile menu. Tags people in groups with your own labels (Set Label… in the profile menu), their account type and their datacenter, such as `scammer · bot · DC4 AMS`.
- **DM Media Spoiler**: reminds you to turn on Streamer Mode when OBS or a Linux screencast starts. It does not hide anything itself, because exDesktop lets plugins toggle Streamer Mode but not read whether it is on.
- **exDesktop Updater**: opens exDesktop's own update window from the main menu.

Tests: `<exDesktop>/python/python.exe -B tests/run.py <exDesktop>/python/extera <folder with websocket-client>`
