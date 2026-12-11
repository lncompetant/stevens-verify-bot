#include "User.h"

User::User() {} 

User::User(string newDiscordId, string newGuildId, string newEmail, string newVerifiedAt) { 
    discordId = newDiscordId;
    guildId = newGuildId;
    email = newEmail;
    verifiedAt = newVerifiedAt;
}

string User::getDiscordId() {
    return discordId;
}
string User::getGuildId() {
    return guildId;
}
string User::getEmail() {
    return email;
}
string User::getVerifiedAt() {
    return verifiedAt;
}

bool User::isValid() { //makes sure all fields are filled in and email is valid
    return discordId != "" && guildId != "" && email != "" && verifiedAt != "";
}

string User::makeCsvRow() { //converts to csv format
    return discordId + "," + guildId + "," + email + "," + verifiedAt;
}

bool User::setFromCsvRow(string row) { //fills in fields, false if invalid
    string fields[4]; //array of columns (discordId, guildId, email, verifiedAt)
    int fieldColumn = 0; //current column
    string current = ""; //text of current column
    int length = row.size();
    for (int i = 0; i < length; i++) { //works character by character
        char character = row[i];
        if (character == ',') {
            if (fieldColumn >= 3) { //proper number of commas/columns
                return false;
            }
            fields[fieldColumn] = current;
            fieldColumn++;
            current = "";
        } else {
            current = current + character;
        }
    }
    fields[fieldColumn] = current;  //separate because if statement doesn't run for last column since no comma

    if (fieldColumn != 3) {
        return false; 
    }

    discordId = fields[0];
    guildId = fields[1];
    email = fields[2];
    verifiedAt = fields[3];
    return isValid(); //true if all fields filled in
}
