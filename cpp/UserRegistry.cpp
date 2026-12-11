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

int UserRegistry::findByDiscordId(string discordId) { //returns index of user with ID
    for (int i = 0; i < count; i++) {
        if (users[i].getDiscordId() == discordId) {
            return i;
        }
    }
    return -1;
}

int UserRegistry::findByDiscordAndGuild(string discordId, string guildId) { //returns index of user with ID and server, -1 if not found
    for (int i = 0; i < count; i++) {
        if (users[i].getDiscordId() == discordId && users[i].getGuildId() == guildId) {
            return i;
        }
    }
    return -1;
}

User UserRegistry::getUser(int index) {
    return users[index];
}

bool UserRegistry::addUser(User newUser) {
    if (!newUser.isValid()) {
        return false;
    }
    if (findByDiscordAndGuild(newUser.getDiscordId(), newUser.getGuildId()) != -1) {
        return false;  //account is already verified in server
    }
    if (count >= MAX_USERS) {
        return false;
    }
    users[count] = newUser;
    count++;
    return true;
}

// Checks the inputs, adds the user, and saves the new row to the CSV file.
// Returns "ADDED", "EXISTS", or "ERROR: <reason>".
string UserRegistry::addNewUser(string discordId, string guildId, string email) {
    if (!validator.isAllDigits(discordId)) {
        return "ERROR: Discord ID must be digits only";
    }
    if (!validator.isAllDigits(guildId)) {
        return "ERROR: server ID must be digits only";
    }
    if (!validator.isValidEmail(email)) {
        return "ERROR: not a valid @stevens.edu email";
    }
    if (findByDiscordAndGuild(discordId, guildId) != -1) {
        return "EXISTS";
    }
    if (count >= MAX_USERS) {
        return "ERROR: registry is full";
    }

    string now = to_string(time(0));  // current time in seconds since 1970
    User newUser(discordId, guildId, validator.toLower(email), now);

    addUser(newUser);
    if (!appendToCsv(newUser)) {
        return "ERROR: could not write to the CSV file";
    }
    return "ADDED";
}

int UserRegistry::removeUser(string discordId) {
    int removed = 0;
    int write = 0;  // where the next kept user goes

    for (int read = 0; read < count; read++) {
        if (users[read].getDiscordId() == discordId) {
            removed++;  // skip this one
        } else {
            users[write] = users[read];  // shift it down over any gap
            write++;
        }
    }
    count = write;
    return removed;
}


// ---------- CSV file ----------
void UserRegistry::loadFromCsv() {
    count = 0;  // start fresh so loading twice never makes duplicates

    ifstream inFile(csvPath);
    if (!inFile.is_open()) {
        return;  // no file yet means nobody is verified yet
    }

    string line;
    while (getline(inFile, line)) {
        // Files saved on Windows end lines with an extra '\r'
        if (line.size() > 0 && line[line.size() - 1] == '\r') {
            line.pop_back();
        }
        if (line == "" || line.substr(0, 10) == "discord_id") {
            continue;  // skip blank lines and the header row
        }

        User u;
        if (u.setFromCsvRow(line)) {
            addUser(u);  // skips duplicates and stops adding if full
        }
    }
    inFile.close();
}

bool UserRegistry::saveToCsv() {
    ofstream outFile(csvPath);  // this overwrites the file
    if (!outFile.is_open()) {
        return false;
    }

    outFile << CSV_HEADER << endl;
    for (int i = 0; i < count; i++) {
        outFile << users[i].toCsvRow() << endl;
    }
    outFile.close();
    return true;
}

bool UserRegistry::appendToCsv(User newUser) {
    // If the file is missing or empty, we need to write the header row first
    ifstream checkFile(csvPath);
    string firstLine;
    bool needHeader = !getline(checkFile, firstLine);
    checkFile.close();

    ofstream outFile(csvPath, ios::app);  // ios::app = add to the end
    if (!outFile.is_open()) {
        return false;
    }
    if (needHeader) {
        outFile << CSV_HEADER << endl;
    }
    outFile << newUser.toCsvRow() << endl;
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

// ---------- display ----------
void UserRegistry::printAll() {
    if (count == 0) {
        cout << "No verified users yet." << endl;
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
    cout << count << " row(s)." << endl;
}

void UserRegistry::printByDiscordId(string discordId) {
    bool found = false;
    for (int i = 0; i < count; i++) {
        if (users[i].getDiscordId() == discordId) {
            cout << "  server " << users[i].getGuildId() << " | " << users[i].getEmail()
                 << " | " << users[i].getVerifiedAt() << endl;
            found = true;
        }
    }
    if (!found) {
        cout << "Not found." << endl;
    }
}

// Uses two arrays side by side: one for server IDs, one for how many users each has.
void UserRegistry::printCountPerServer() {
    if (count == 0) {
        cout << "No verified users yet." << endl;
        return;
    }

    string guilds[MAX_USERS];
    int counts[MAX_USERS];
    int unique = 0;  // how many different servers we have seen so far

    for (int i = 0; i < count; i++) {
        string guild = users[i].getGuildId();

        int found = -1;
        for (int j = 0; j < unique; j++) {
            if (guilds[j] == guild) {
                found = j;
                break;
            }
        }

        if (found == -1) {
            guilds[unique] = guild;
            counts[unique] = 1;
            unique++;
        } else {
            counts[found]++;
        }
    }

    for (int j = 0; j < unique; j++) {
        cout << "Server " << guilds[j] << ": " << counts[j] << " user(s)" << endl;
    }
}
