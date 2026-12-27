# Pixoo NFL scoreboard

Live NFL scores and animations on a Divoom Pixoo 64, controlled from your phone.

You need a Pixoo 64 and a Raspberry Pi (or similar Debian or Ubuntu computer) that stays on,
on the same Wi-Fi. This is an unofficial fan project, not affiliated with the NFL, ESPN or Divoom.

## Install on the Pi

```
unzip pixoo-nfl.zip
cd pixoo-nfl
bash install.sh
```

It prints an address like `http://192.168.x.x:8064`. Open that on a phone on the same Wi-Fi.
Use the program only on your home network: anyone on it can open the remote, and there is no password.

## Using it

- **My team** follows one team, the Colts until you pick yours under Settings: it comes on 30 minutes before kickoff and leaves 15 minutes after the final.
- **Tap any game** to switch to it. When it ends, the board goes back to My team.
- **Red Zone** follows every live game. It jumps to any team inside the 20, splits the screen for two,
  and plays the animation for every touchdown. Otherwise it lists all the live games.
- **Clock** gives the Pixoo back to its normal face.
- **Practice** plays made-up games, one for each mode, so you can see everything without a live one.
- **TV delay** holds scores back so the board doesn't spoil the play. Start around 30 seconds for streaming.

Settings are saved in `config.json`. `pregame_minutes` and `final_minutes` can only be changed there;
restart afterwards.

## Add it to your home screen

- **iPhone or iPad:** open the page in Safari, tap Share, then Add to Home Screen.
- **Android:** open the page in Chrome, tap the menu, then Add to Home screen.

## Team logos

None are included. On the remote, pick a team under **Team logos** and choose an image. PNGs with a
clear background work best. Teams without one show their abbreviation. You can also put files named
like `IND.png` straight into the `logos` folder.

## Updating

Unzip the new version over the old one with `unzip -o pixoo-nfl.zip`, then restart.
Your settings and logos are kept.

## If something is wrong

- **"Can't reach the Pixoo":** find its IP address in the Divoom app's device settings and enter it on the remote.
  Reserve that address in your router so it doesn't change.
- **"Loading" before animations:** the Pixoo couldn't download them from the Pi, so they were sent the slow way.
  Check that nothing blocks port 8064 on the Pi.
- **See what it's doing:** `journalctl -u pixoo-nfl -f`
- **Restart:** `sudo systemctl restart pixoo-nfl`
- **Remove:** `sudo systemctl disable --now pixoo-nfl && sudo rm /etc/systemd/system/pixoo-nfl.service`

## Files

- `draw.py`: scoreboard layout, colors and animations
- `scores.py`: ESPN feed (unofficial, so it can change without notice) and big-play detection
- `logos.py`: the team pictures you add
- `pixoo.py`: talks to the display
- `app.py`, `remote.html`: the program and the phone page
