#ifndef USER_H
#define USER_H

#include <string>
using namespace std;

class User {
private:
    string discordId;
    string guildId; //discord server ID
    string email;
    string verifiedAt; //in unix time

public:
    User();
    User(string newDiscordId, string newGuildId, string newEmail, string newVerifiedAt);
    string getDiscordId();
    string getGuildId();
    string getEmail();
    string getVerifiedAt();
    string makeCsvRow();
    bool setFromCsvRow(string row);
    bool isValid();
};

#endif
