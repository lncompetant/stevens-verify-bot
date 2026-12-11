# Stevens Discord Verification Bot

Python bot (Discord + email) that calls a C++ program (users, CSV file, validation).

## Run it (from this folder)

1. Build the C++ program
   - Mac/Linux:  `cd cpp && make && cd ..`
   - Windows:    `cd cpp` then
     `g++ -std=c++17 main.cpp User.cpp UserRegistry.cpp Validator.cpp -o ../verifier.exe` then `cd ..`
2. `pip install -r requirements.txt`
3. Copy `.env.example` to `.env` and fill in DISCORD_TOKEN, SMTP_USER, SMTP_PASS
   (on Windows also set VERIFIER_PATH=./verifier.exe)
4. `python bot.py`
5. In your #verify channel, run `/setup_verify`

Never share or upload your `.env` file.

## Files
- `bot.py`            Discord bot, sends the email code, calls the C++ program
- `cpp/`              C++ source: User, UserRegistry, Validator, main
- `verified_users.csv` is created automatically in the folder you run from
