#ifndef USER_H
#define USER_H

#include <string>
using namespace std;

// One verified person on one Discord server (one row of the CSV file).
class User {
private:
    string discordId;
    string guildId;      // the Discord server the user verified in
    string email;
    string verifiedAt;   // when they verified (Unix time: seconds since 1970)

public:
    User();  // makes an empty User (needed so we can make an array of Users)
    User(string newDiscordId, string newGuildId, string newEmail, string newVerifiedAt);

    string getDiscordId();
    string getGuildId();
    string getEmail();
    string getVerifiedAt();

    bool isValid();                  // true if every field is filled in
    string toCsvRow();               // turns this User into "id,server,email,time"
    bool setFromCsvRow(string row);  // fills this User from a CSV line (false if bad line)
};

#endif
