# Clinic Waiting Line

See your place in line on your phone, step out without losing it, and get told when to come back.

![Patient screens](docs/patient-screens.png)

![Staff screen](docs/staff-screen.png)

## Features

- Join by scanning a QR code, with no app and no name needed
- Live place in line, with a "head back now" alert
- Staff call the next person to a room with one button
- Works for people without a phone too

## Built with

Python, Flask, SQLite, JavaScript, pytest

## Try it

1. Install [Python](https://www.python.org/downloads/) 3.10 or newer. On Windows, tick **Add python.exe to PATH**.
2. On this page, press the green **Code** button, then **Download ZIP**, and unzip it.
3. **Windows:** double-click `start.bat`. **Mac or Linux:** run `sh start.sh` in a terminal.

Two pages open in your browser: the patient page and the staff page.

1. On the staff page, enter the PIN shown in the black window, then press **Add 5 made-up patients**.
2. On the patient page, press **Join the line**. You'll see 5 people ahead of you.
3. Back on the staff page, pick a room, press the green **Call** button, then **Done**. Keep going.
4. Watch the patient page. It counts down by itself until it's your turn.

To try it on your phone, open **QR sign** on the staff page and scan the code. Your phone must be on the same Wi-Fi.

Demo only. Not secured for real patient use.
