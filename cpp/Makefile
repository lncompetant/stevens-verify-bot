CXX = g++
CXXFLAGS = -std=c++17 -Wall -Wextra -pedantic
SRC = main.cpp User.cpp UserRegistry.cpp Validator.cpp
OUT = ../verifier

$(OUT): $(SRC) User.h UserRegistry.h Validator.h
	$(CXX) $(CXXFLAGS) $(SRC) -o $(OUT)

clean:
	rm -f $(OUT)
