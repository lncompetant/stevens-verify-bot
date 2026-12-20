#include "Validator.h"

#include <cstdlib>
#include <random>

Validator::Validator() {
    allowedDomain = "stevens.edu";  // change this line to use another school

    //ALUMNI_EMAIL_DOMAINS is a comma separated list, e.g. "alumni.stevens.edu,example.org".
    //The Python bot reads the same variable from .env, so both sides agree.
    const char* extra = getenv("ALUMNI_EMAIL_DOMAINS");
    if (extra != nullptr) {
        string list = toLower(string(extra)) + ",";
        string current = "";
        int length = list.size();
        for (int i = 0; i < length; i++) {
            if (list[i] == ',') {
                if (current != "") {
                    extraDomains.push_back(current);
                }
                current = "";
            } else if (list[i] != ' ') { //spaces around commas are ignored
                current = current + list[i];
            }
        }
    }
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

bool Validator::isNumbers(string text) {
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

bool Validator::isAllowedDomain(string domain) {
    if (domain == allowedDomain) {
        return true;
    }
    int count = extraDomains.size();
    for (int i = 0; i < count; i++) {
        if (domain == extraDomains[i]) {
            return true;
        }
    }
    return false;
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

    //Everything after the '@' must be exactly an allowed domain.
    //(This rejects name@evilstevens.edu and name@stevens.edu.evil.com)
    string domain = lower.substr(at + 1);
    if (!isAllowedDomain(domain)) {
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
