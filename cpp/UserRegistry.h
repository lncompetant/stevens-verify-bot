#ifndef USERREGISTRY_H
#define USERREGISTRY_H

#include <string>
#include "User.h"
#include "Validator.h"
using namespace std;

const int MAX_USERS = 2000; //max users stored in the array, arbitrary just at 2000 for now

class UserRegistry {
private:
    User users[MAX_USERS];  
    int count; //number of users in array, not total number of accounts since one user can have multiple accounts on different servers      
    string csvPath;        
    Validator validator; 

public:
    UserRegistry(string path);
    User getUser(int index);
    string registerUser(string discordId, string guildId, string email);
    bool appendToCsv(User newUser);
    bool addToArray(User newUser);
    int getUniqueEmailCount();
    int removeUser(string discordId);
    int removeUserFromServer(string discordId, string guildId);
    void printCsvRows();
    int findByDiscordId(string discordId);
    int findByDiscordAndGuild(string discordId, string guildId);
    bool overwriteCsv();
    void printAllUsers();
    void printByDiscordId(string discordId);
    void printCountPerServer();
    void addArrayFromCsv();
};

#endif
