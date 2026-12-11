#ifndef VALIDATOR_H
#define VALIDATOR_H

#include <string>
using namespace std;

//Checks emails and IDs, and makes verification codes.
class Validator {
private:
    string allowedDomain;  //the school's email domain

public:
    Validator();  //sets the domain to "stevens.edu"

    bool isValidEmail(string email); 
    string generateCode();           
    bool isAllDigits(string text);
    string toLower(string text); //VScode was giving me issues with standard library functions, so I wrote my own toLower function, so I made my own
                                //so I made my own toLower function
};

#endif
