#include "Validator.h"

#include <random>

Validator::Validator() {
    allowedDomain = "stevens.edu";  // change this line to use another school
}

string Validator::toLower(string text) { //VScode was giving me issues with standard library functions, so I wrote my own toLower function, so I made my own
    int length = text.size();
    for (int i = 0; i < length; i++) {
        if (text[i] >= 'A' && text[i] <= 'Z') {
            text[i] = text[i] - 'A' + 'a';
        }
    }
    return text;
}

bool Validator::isAllDigits(string text) {
    int length = text.size();
    if (length == 0) { //if there is no text, then it is not all digits
        return false;
    }
    for (int i = 0; i < length; i++) {
        if (text[i] < '0' || text[i] > '9') { //if it is not between 0 and 9, it's not a number
            return false;
        }
    }
    return true;
}

bool Validator::isValidEmail(string email) { 
    if (email.size() == 0 || email.size() > 100) { //checks for empty or egregiously long emails
        return false;
    }

    string lower = toLower(email);

    //There must be exactly one '@', with something before it
    int at = lower.find('@');
    if (at == -1 || at == 0) {
        return false;
    }
    int secondAt = lower.find('@', at + 1);
    if (secondAt != -1) {
        return false;
    }

    //Everything after the '@' must be exactly "stevens.edu".
    //(This rejects name@evilstevens.edu and name@stevens.edu.evil.com)
    string domain = lower.substr(at + 1);
    if (domain != allowedDomain) {
        return false;
    }

    //Before the '@', only letters, digits and . _ % + - are allowed
    for (int i = 0; i < at; i++) {
        char c = lower[i];
        bool ok = (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') ||
                  c == '.' || c == '_' || c == '%' || c == '+' || c == '-';
        if (!ok) {
            return false;
        }
    }
    return true;
}

string Validator::generateCode() {
    //random_device gives unpredictable numbers (better than rand() for a security code)
    random_device device;
    int number = device() % 1000000;  // 0 to 999999

    string code = to_string(number);
    while (code.size() < 6) {
        code = "0" + code;  // pad with leading zeros so it is always 6 digits
    }
    return code;
}
