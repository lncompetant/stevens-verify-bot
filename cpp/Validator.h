#ifndef VALIDATOR_H
#define VALIDATOR_H

#include <string>
#include <vector>
using namespace std;

//Checks emails and IDs, and makes verification codes.
class Validator {
private:
    string allowedDomain;  //the school's email domain
    vector<string> extraDomains; //extra accepted domains (alumni), read from ALUMNI_EMAIL_DOMAINS

public:
    Validator();  //sets the domain to "stevens.edu" and loads any extra domains from the environment

    bool isValidEmail(string email); 
    bool isAllowedDomain(string domain); //true for stevens.edu or any extra domain
    string generateCode();           
    bool isNumbers(string text);
    string toLower(string text); //VScode was giving me issues with standard library functions, so I wrote my own toLower function, so I made my own
                                //so I made my own toLower function
};

#endif
