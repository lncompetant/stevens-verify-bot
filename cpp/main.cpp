#include <iostream>
#include <string>
#include "UserRegistry.h"
#include "Validator.h"

using namespace std;

const string CSV_FILE = "verified_users.csv";

void printMenu() {
    cout << endl;
    cout << "=== Stevens Verification Admin ===" << endl;
    cout << "1. List all verified users" << endl;
    cout << "2. Search by Discord ID" << endl;
    cout << "3. Add a user" << endl;
    cout << "4. Remove a user (all servers)" << endl;
    cout << "5. Count users per server" << endl;
    cout << "6. Count unique emails" << endl;
    cout << "0. Exit" << endl;
}

void runAdminMenu() { //does actions to csv stated in the prints of the function right above
    UserRegistry registry(CSV_FILE);
    registry.loadFromCsv();

    bool running = true;
    while (running) {
        printMenu();

        string choice;
        cout << "Choose an option: ";
        if (!getline(cin, choice)) { //stops crashes if input is closed
            break; 
        }

        if (choice.size() != 1) { //reloops if not applicable input
            cout << "Please enter a single number from the menu." << endl;
            continue;
        }

        switch (choice[0]) { //does exactly what the print menu function says
            case '1':
                registry.printAll();
                break;

            case '2': {
                string discordId;
                cout << "Discord ID: ";
                getline(cin, discordId);
                registry.printByDiscordId(discordId);
                break;
            }

            case '3': {
                string discordId, guildId, email;
                cout << "Discord ID: ";
                getline(cin, discordId);
                cout << "Server ID: ";
                getline(cin, guildId);
                cout << "Stevens email: ";
                getline(cin, email);
                cout << registry.addNewUser(discordId, guildId, email) << endl;
                break;
            }

            case '4': {
                string discordId;
                cout << "Discord ID to remove: ";
                getline(cin, discordId);
                int removed = registry.removeUser(discordId);
                if (removed == 0) {
                    cout << "Not found." << endl;
                } else if (registry.saveToCsv()) {
                    cout << "Removed " << removed << " row(s)." << endl;
                } else {
                    cout << "Removed in memory, but could not save the CSV file!" << endl;
                }
                break;
            }

            case '5':
                registry.printCountPerServer();
                break;

            case '6':
                cout << "Unique emails: " << registry.getUniqueEmailCount() << endl;
                break;

            case '0':
                running = false;
                break;

            default:
                cout << "Unknown option." << endl;
                break;
        }
    }
}

// argc = how many words were typed after the program name (plus the name itself).
// argv = those words. (This is the standard way C++ receives them; we just copy
// each one into a normal string right away.)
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
            cout << "OK" << endl;
        } else {
            cout << "INVALID" << endl;
        }
        return 0;
    }

    if (command == "generate-code" && argc == 2) {
        cout << validator.generateCode() << endl;
        return 0;
    }

    if (command == "check" && argc == 3) {
        string discordId = argv[2];
        if (!validator.isAllDigits(discordId)) {
            cerr << "Discord ID must be digits only" << endl;
            return 1;
        }

        UserRegistry registry(CSV_FILE);
        registry.loadFromCsv();

        int index = registry.findByDiscordId(discordId);
        if (index == -1) {
            cout << "NOT_VERIFIED" << endl;
        } else {
            User found = registry.getUser(index);
            cout << "VERIFIED " << found.getEmail() << endl;
        }
        return 0;
    }

    if (command == "add" && argc == 5) {
        string discordId = argv[2];
        string guildId = argv[3];
        string email = argv[4];

        UserRegistry registry(CSV_FILE);
        registry.loadFromCsv();

        string result = registry.addNewUser(discordId, guildId, email);
        if (result.substr(0, 5) == "ERROR") {
            cerr << result << endl;
            return 1;
        }
        cout << result << endl;
        return 0;
    }

    cerr << "Usage:" << endl;
    cerr << "  verifier validate-email <email>" << endl;
    cerr << "  verifier generate-code" << endl;
    cerr << "  verifier check <discord_id>" << endl;
    cerr << "  verifier add <discord_id> <guild_id> <email>" << endl;
    cerr << "  verifier            (admin menu)" << endl;
    return 2;
}
