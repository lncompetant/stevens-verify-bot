#include "UserRegistry.h"
#include <ctime>
#include <fstream>
#include <iomanip>
#include <iostream>

const string CSV_HEADER = "discord_id,guild_id,email,verified_at";

UserRegistry::UserRegistry(string path) {
    csvPath = path;
    count = 0;
}

User UserRegistry::getUser(int index) {
    return users[index];
}

int UserRegistry::findByDiscordId(string discordId) { //returns index of first user with ID
    for (int i = 0; i < count; i++) {
        if (users[i].getDiscordId() == discordId) {
            return i;
        }
    }
    return -1;
}

int UserRegistry::findByDiscordAndGuild(string discordId, string guildId) { //returns index of user with ID and server
    for (int i = 0; i < count; i++) {
        if (users[i].getDiscordId() == discordId && users[i].getGuildId() == guildId) {
            return i;
        }
    }
    return -1;
}

bool UserRegistry::addToArray(User newUser) {
    if (!newUser.isValid() || findByDiscordAndGuild(newUser.getDiscordId(), newUser.getGuildId()) != -1 || count >= MAX_USERS) {
        return false;
    }
    users[count] = newUser;
    count++;
    return true;
}

int UserRegistry::removeUser(string discordId) {
    int removed = 0;
    int write = 0;
    for (int read = 0; read < count; read++) {
        if (users[read].getDiscordId() == discordId) {
            removed++;
        } else {
            users[write] = users[read];
            write++;
        }
    }
    count = write;
    return removed;
}

void UserRegistry::addArrayFromCsv() {
    count = 0;
    ifstream inFile(csvPath);
    if (!inFile.is_open()) {
        return;
    }
    string line;
    while (getline(inFile, line)) {
        if (line.size() > 0 && line[line.size() - 1] == '\r') {
            line.pop_back();
        }
        if (line == "" || line.substr(0, 10) == "discord_id") {
            continue;
        }
        User u;
        if (u.setFromCsvRow(line)) {
            addToArray(u);
        }
    }
    inFile.close();
}

bool UserRegistry::overwriteCsv() {
    ofstream outFile(csvPath);
    if (!outFile.is_open()) {
        return false;
    }

    outFile << CSV_HEADER << endl;
    for (int i = 0; i < count; i++) {
        outFile << users[i].makeCsvRow() << endl;
    }
    outFile.close();
    return true;
}

bool UserRegistry::appendToCsv(User newUser) {
    ifstream checkFile(csvPath);
    string firstLine;
    bool needHeader = !getline(checkFile, firstLine);
    checkFile.close();

    ofstream outFile(csvPath, ios::app);
    if (!outFile.is_open()) {
        return false;
    }
    if (needHeader) {
        outFile << CSV_HEADER << endl;
    }
    outFile << newUser.makeCsvRow() << endl;
    outFile.close();
    return true;
}

int UserRegistry::getUniqueEmailCount() {
    string emails[MAX_USERS];
    int unique = 0;

    for (int i = 0; i < count; i++) {
        string email = users[i].getEmail();

        bool found = false;
        for (int j = 0; j < unique; j++) {
            if (emails[j] == email) {
                found = true;
                break;
            }
        }

        if (!found) {
            emails[unique] = email;
            unique++;
        }
    }
    return unique;
}

string UserRegistry::registerUser(string discordId, string guildId, string email) {
    if (!validator.isNumbers(discordId)) {
        return "Error: Discord ID must be only numbers";
    }
    if (!validator.isNumbers(guildId)) {
        return "Error: server ID must be numbers only";
    }
    if (!validator.isValidEmail(email)) {
        return "Error: not a valid @stevens.edu email";
    }
    if (findByDiscordAndGuild(discordId, guildId) != -1) {
        return "Error: user already verified on this server";
    }
    if (count >= MAX_USERS) {
        return "Error: registry full";
    }

    string currentTime = to_string(time(0));
    User newUser(discordId, guildId, validator.toLower(email), currentTime);

    addToArray(newUser);
    if (!appendToCsv(newUser)) {
        return "Error: could not write to the CSV file";
    }
    return "ADDED";
}

void UserRegistry::printAllUsers() {
    if (count == 0) {
        cout <<"No verified users" << endl;
        return;
    }
    cout << left << setw(20) << "Discord ID" << setw(20) << "Server ID"
         << setw(30) << "Email" << "Verified at" << endl;
    for (int i = 0; i < count; i++) {
        cout << left << setw(20) << users[i].getDiscordId()
             << setw(20) << users[i].getGuildId()
             << setw(30) << users[i].getEmail()
             << users[i].getVerifiedAt() << endl;
    }
}

void UserRegistry::printByDiscordId(string discordId) {
    bool found = false;
    for (int i = 0; i < count; i++) {
        if (users[i].getDiscordId() == discordId) {
            cout <<"  server " << users[i].getGuildId() << " | " << users[i].getEmail()
                 <<" | " << users[i].getVerifiedAt() << endl;
            found = true;
        }
    }
    if (!found) {
        cout << "Not found" << endl;
    }
}

void UserRegistry::printCountPerServer() {
    if (count == 0) {
        cout << "No verified users" << endl;
        return;
    }
    string guilds[MAX_USERS];
    int counts[MAX_USERS];
    int uniqueServers = 0;
    for (int i = 0; i < count; i++) {
        string guild = users[i].getGuildId();
        int found = -1;
        for (int j = 0; j < uniqueServers; j++) {
            if (guilds[j] == guild) {
                found = j;
                break;
            }
        }
        if (found == -1) {
            guilds[uniqueServers] = guild;
            counts[uniqueServers] = 1;
            uniqueServers++;
        } else {
            counts[found]++;
        }
    }
    for (int j = 0; j < uniqueServers; j++) {
        cout <<"Server " << guilds[j] << ": " << counts[j] << " users" << endl;
    }
}
int UserRegistry::removeUserFromServer(string discordId, string guildId) { //removes one server's record only
    int removed = 0;
    int write = 0;
    for (int read = 0; read < count; read++) {
        if (users[read].getDiscordId() == discordId && users[read].getGuildId() == guildId) {
            removed++;
        } else {
            users[write] = users[read];
            write++;
        }
    }
    count = write;
    return removed;
}

void UserRegistry::printCsvRows() { //one csv row per line, no header (the Python bot reads this)
    for (int i = 0; i < count; i++) {
        cout << users[i].makeCsvRow() << endl;
    }
}