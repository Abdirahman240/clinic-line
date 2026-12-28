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

## Run it

You need Python 3.10 or newer and Git.

```
git clone https://github.com/Abdirahman240/clinic-line
cd clinic-line
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python app.py
```

On Mac or Linux, use `.venv/bin/python`. The staff PIN and the page addresses show in the terminal.

Demo only. Not secured for real patient use.
