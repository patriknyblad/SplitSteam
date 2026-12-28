# Hardware tests

Fill in the result, the date and the version. Automated tests cover the
installer's logic and the broker's logic, not anything below.

## Phase 1: install, update, first start

| # | Do this | Expect | Result |
|---|---|---|---|
| 1 | Run the one-liner | All system checks pass. It shows the plan, asks once, and asks for your password once. It ends with "Done!" | |
| 2 | `splitsteam doctor` | Only ticks | |
| 3 | `splitsteam doctor --gpu` | Your AMD card, with driver name `radv` | |
| 4 | `sudo ausearch -m avc -ts recent` | Nothing about `splitsteam` or `broker.py` | |
| 5 | Run the one-liner again, choose `r` | No password prompt. Nothing is downloaded except splitsteam itself | |
| 6 | Quit Steam. `splitsteam play`, press a button on each controller | Two Steam windows, each showing a login screen | |
| 7 | Run the one-liner while playing | It refuses, because a session is running | |
| 8 | Quit Steam in one window | The other keeps running | |
| 9 | Ctrl+C in the terminal | Both windows close. `ls /dev/splitsteam` says it doesn't exist | |
| 10 | After the next release, run the one-liner | It shows the notes and updates. Both players are still logged in | |
| 11 | `splitsteam rollback` | `splitsteam version` shows the old version | |
