# Making a small camera car stop when it should

Review of the example code for the Keyestudio KS5017 (ESP32-CAM) and the stop-if-silent logic that fixes its main risk. Written with AI agents.

The maker's code isn't copied here (their repo has no licence): https://github.com/keyestudio/KS5017-Keyestudio-Vision-Smart-Car. Line numbers in `REVIEW.md` refer to their `4_VideoCar` files.

Status: the logic is tested on a computer, and the full improved sketch compiles. **It has never run on a car.**

    g++ -std=c++11 -I. test_safety.cpp -o t && ./t

The car also refuses late commands: a controller claims it, every move carries a rising number, and anything older than the last command seen is ignored. A stop always works. `safety.h` holds that logic, and `bridge/` is a Python client for it:

    cd bridge && python3 -m unittest discover -s tests

Some of those tests compile `safety.h` and drive it over local HTTP.
