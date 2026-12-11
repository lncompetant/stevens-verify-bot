#ifndef USERREGISTRY_H
#define USERREGISTRY_H

#include <string>

#include "User.h"
#include "Validator.h"
using namespace std;

const int MAX_USERS = 2000; //max users stored in the array

class UserRegistry {
private:
    User users[MAX_USERS];  
    int count; //number of users in array, not total number of accounts since one user can have multiple accounts on different servers      
    string csvPath;        
    Validator validator; 

public:
    UserRegistry(string path);

    // --- CSV file ---
    void loadFromCsv();           // file -> array (a missing file means nobody yet)
    bool saveToCsv();             // array -> file (rewrites the whole file)
    bool appendToCsv(User newUser);  // adds one row to the end of the file

    // --- array operations ---
    bool addUser(User newUser);                   // false if already there or array is full
    string addNewUser(string discordId, string guildId, string email);  // checks, adds, saves
    int removeUser(string discordId);             // removes ALL rows for this ID
    int findByDiscordId(string discordId);        // index, or -1 if not found
    int findByDiscordAndGuild(string discordId, string guildId);  // index, or -1
    User getUser(int index);
    int getUniqueEmailCount(); // how many unique emails are in the array

    // --- display (used by the admin menu) ---
    void printAll();
    void printByDiscordId(string discordId);
    void printCountPerServer();
};

#endif
