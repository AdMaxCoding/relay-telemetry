#include "detector.hpp"
#include <iostream>
#include <stdexcept>

using namespace relay;
void check(bool condition) {
    if (!condition)
        throw std::logic_error("Detector expectation failed");
}
int main() {
    check(decode("101#6603")->value == 87.0);
    check(decode("103#CEFF")->value == -5.0);
    for (auto bad :
         {"101#-000", "xxx#6603", "102#FFFF", "101#12", "105#E903", "101#zzzz", "700#0000"})
        check(!decode(bad));
    Detector d;
    d.step(10, {"101#6603"});
    check(d.step(509, {}).changes.empty());
    check(d.step(510, {}).changes.at(0).opened);
    check(d.step(600, {}).changes.empty());
    check(!d.step(700, {"101#6603"}).changes.at(0).opened);
    Detector temp;
    for (int t = 0; t < 3000; t += 500)
        check(temp.step(t, {"103#8403"}).changes.empty());
    check(temp.step(3000, {"103#8403"}).changes.at(0).opened);
    check(temp.step(3500, {"103#5203"}).changes.empty());
    check(!temp.step(4000, {"103#4803"}).changes.at(0).opened);
    Detector gap;
    gap.step(0, {"103#8403"});
    check(gap.step(3500, {"103#8403"}).changes.empty());
    std::cout << "Detector tests passed\n";
}
