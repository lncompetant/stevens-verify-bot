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

Brayden Nguyen, Recitation RI: Made User.cpp, User.h, and some parts of main.cpp
Joseph Murdock, Recitation RK, : Made UserRegistry.h, UserRegistry.cpp, Validator.h, and Validator.cpp

AI wrote all the python code and some parts of main.cpp

IF YOU ARE A TA AND WANT TO RUN THIS BOT TO TEST, PLEASE EMAIL BNGUYEN7@STEVENS.EDU FOR THE ENV FILE SINCE IT CONTAINS SENSITIVE INFO.
ALSO EMAIL FOR AN INVITE TO THE TEST DISCORD THAT WE USED THIS BOT IN.