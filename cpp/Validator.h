#ifndef VALIDATOR_H
#define VALIDATOR_H

#include <string>
using namespace std;

// Checks emails and IDs, and makes verification codes.
class Validator {
private:
    string allowedDomain;  // the school's email domain

public:
    Validator();  // sets the domain to "stevens.edu"

    bool isValidEmail(string email);  // true only for name@stevens.edu
    string generateCode();            // a 6-digit code like "048213"
    bool isNumbers(string text);      // true if text is only the digits 0-9
    string toLower(string text);      // "Name@Stevens.EDU" -> "name@stevens.edu"
};

#endif
