#include <iostream>
#include <string>
#include "UserRegistry.h"
#include "Validator.h"

using namespace std;

const string CSV_FILE = "verified_users.csv";

void menuOptions() {
    cout <<endl;
    cout <<"Verify Bot Admin Panel" << endl;
    cout <<"1. List verified users" << endl;
    cout <<"2. Search user by Discord ID" << endl;
    cout <<"3. Add user" << endl;
    cout <<"4. Remove a user from all servers" << endl;
    cout <<"5. Count users per server" << endl;
    cout <<"6. Count unique emails verified" << endl;
    cout <<"0. Exit" << endl;
    cout <<"Choose an option: ";
}

void runAdminMenu() { //does actions to csv stated in the prints of the function right above
    UserRegistry registry(CSV_FILE);
    registry.addArrayFromCsv();

    bool running = true;
    while (running) {
        menuOptions();
        string choice;
        if (!getline(cin, choice)) { //stops crashes if input is closed with ctrl c on menu
            break; 
        }

        if (choice.size()!=1) { //since only the first character is checked, stops an input like 12 from reading as 1
            cout <<"Enter a single number" << endl;
            continue;
        }

        switch (choice[0]) { //does exactly what the print menu function says
            case '1':
                registry.printAllUsers();
                break;

            case '2': {
                string discordId;
                cout <<"Discord ID: ";
                getline(cin, discordId);
                registry.printByDiscordId(discordId);
                break;
            }

            case '3': {
                string discordId, guildId, email;
                cout <<"Discord ID: ";
                getline(cin, discordId);
                cout <<"Server ID: ";
                getline(cin, guildId);
                cout <<"Stevens email: ";
                getline(cin, email);
                cout <<registry.registerUser(discordId, guildId, email) << endl;
                break;
            }

            case '4': {
                string discordId;
                cout <<"Discord ID: ";
                getline(cin, discordId);
                int removed = registry.removeUser(discordId);
                if (removed == 0) {
                    cout <<"User not found" << endl;
                } else if (registry.overwriteCsv()) {
                    cout <<"Removed user from" << removed << " servers" << endl;
                } else {
                    cout <<"Error" << endl;
                }
                break;
            }

            case '5':
                registry.printCountPerServer();
                break;

            case '6':
                cout <<"Unique emails: " << registry.getUniqueEmailCount() << endl;
                break;

            case '0':
                running = false;    
                break;

            default:
                cout <<"Invalid option" << endl;
                break;
        }
    }
}//AI GENERATED SECTION
int main(int argc, char* argv[]) {
    if (argc == 1) {
        runAdminMenu();
        return 0;
    }

    string command = argv[1];
    Validator validator;

    if (command == "validate-email" && argc == 3) {
        string email = argv[2];
        if (validator.isValidEmail(email)) {
            cout <<"VALID" << endl;
        } else {
            cout <<"NOT_VALID" << endl;
        }
        return 0;
    }

    if (command == "generate-code" && argc == 2) {
        cout <<validator.generateCode() << endl;
        return 0;
    }

    if (command == "check" && argc == 3) {
        string discordId = argv[2];
        if (!validator.isNumbers(discordId)) {
            cerr <<"Discord ID must be numbers only" << endl;
            return 1;
        }

        UserRegistry registry(CSV_FILE);
        registry.addArrayFromCsv();

        int index = registry.findByDiscordId(discordId);
        if (index == -1) {
            cout <<"NOT_VERIFIED" << endl;
        } else {
            User found = registry.getUser(index);
            cout <<"VERIFIED " << found.getEmail() << endl;
        }
        return 0;
    }

    if (command == "add" && argc == 5) {
        string discordId = argv[2];
        string guildId = argv[3];
        string email = argv[4];

        UserRegistry registry(CSV_FILE);
        registry.addArrayFromCsv();

        string result = registry.registerUser(discordId, guildId, email);
        if (result == "ADDED") {
            cout <<"ADDED" << endl;
            return 0;
        }
        if (result.find("already verified") != string::npos) { //this user + server is already in the csv
            cout <<"EXISTS" << endl;
            return 0;
        }
        cerr << result << endl;
        return 1;
    }

    if (command == "remove" && (argc == 3 || argc == 4)) {
        string discordId = argv[2];
        if (!validator.isNumbers(discordId)) {
            cerr <<"Discord ID must be numbers only" << endl;
            return 1;
        }

        UserRegistry registry(CSV_FILE);
        registry.addArrayFromCsv();

        int removed = 0;
        if (argc == 4) { //remove from one server only
            string guildId = argv[3];
            if (!validator.isNumbers(guildId)) {
                cerr <<"Server ID must be numbers only" << endl;
                return 1;
            }
            removed = registry.removeUserFromServer(discordId, guildId);
        } else { //remove from every server
            removed = registry.removeUser(discordId);
        }

        if (removed > 0 && !registry.overwriteCsv()) {
            cerr <<"Could not write to the CSV file" << endl;
            return 1;
        }
        cout <<"REMOVED " << removed << endl;
        return 0;
    }

    if (command == "rows" && argc == 2) {
        UserRegistry registry(CSV_FILE);
        registry.addArrayFromCsv();
        registry.printCsvRows();
        return 0;
    }

    cerr <<"Usage:" << endl; //error messages if the bot somehow messes up though shouldn't be possible
    cerr <<"  verifier validate-email <email>" << endl;
    cerr <<"  verifier generate-code" << endl;
    cerr <<"  verifier check <discord_id>" << endl;
    cerr <<"  verifier add <discord_id> <guild_id> <email>" << endl;
    cerr <<"  verifier remove <discord_id> [guild_id]" << endl;
    cerr <<"  verifier rows" << endl;
    cerr <<"  verifier (admin menu)" << endl;
    return 2;
}
