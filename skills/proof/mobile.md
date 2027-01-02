# Proof on a phone

For native apps and for React Native or Expo. The steps of [SKILL.md](SKILL.md) hold; this is what differs. How a release goes to the store, and how you get back, is in the `platform` skill.

## Which version is on the device

Two things run: the native build and, with React Native, the JavaScript in it. Read both from the installed app, never from the project.

- iOS simulator: `plutil -p "$(xcrun simctl get_app_container booted <bundle id>)/Info.plist" | grep -E 'ShortVersionString|CFBundleVersion'`. An iPhone: `xcrun devicectl device info apps --device <id>`.
- Android: `adb shell dumpsys package <app id> | grep -E 'versionName|versionCode'`.
- JavaScript comes from one of three places: the development server, the bundle inside the build, or an update sent later. With `expo-updates`, `Updates.isEmbeddedLaunch` and `Updates.updateId` tell the last two apart. An update is usually loaded at one start and used at the next, so start the app twice.
- An app that talks to a development server proves the code, not the build. Try a release build once: minified code, other keys and a missing permission text show only there.

## What to try

Besides the points themselves:

1. **The update, not only the fresh install.** Install the version people have, sign in, save something, put the new one over it. A changed store on the device fails only here.
2. **No network**, at the start and in the middle of saving. Then the network comes back.
3. **Permission refused**, and taken away later in the settings: `xcrun simctl privacy booted revoke <service> <bundle id>`, `adb shell pm revoke <app id> <permission>`. `simctl` has no service for the camera or for notifications: refuse those in the dialog, after a fresh install.
4. **Away and back.** Another app in front for a while, then the app ended by the system. What was typed is still there, or its loss is harmless.
5. **The screen**: smallest and largest phone, both themes, keyboard open, the largest text: `xcrun simctl ui booted appearance dark`, `xcrun simctl ui booted content_size accessibility-extra-extra-extra-large`. Pictures with `xcrun simctl io booted screenshot <file>` or `adb exec-out screencap -p > <file>`, and each one opened.
6. **Something is sold**: price and period are readable before the purchase, cancelling the sheet changes nothing, and "Restore purchases" works on a second install.

## What a simulator cannot show

Bluetooth, the real camera, haptics, heat, battery, speed on an old phone, and a purchase with real money. Points that need them are BLOCKED until somebody tries them on a device: write the steps down so that the owner can do them in two minutes. A pass on iOS says nothing about Android.
