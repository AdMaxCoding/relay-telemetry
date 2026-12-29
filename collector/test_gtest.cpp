#include "detector.hpp"
#include <gtest/gtest.h>
using namespace relay;

TEST(Decoder, LittleEndianSignedAndScaled) {
    ASSERT_TRUE(decode("101#6603"));
    EXPECT_DOUBLE_EQ(decode("101#6603")->value, 87.);
    EXPECT_DOUBLE_EQ(decode("103#CEFF")->value, -5.);
    EXPECT_DOUBLE_EQ(decode("104#A00F")->value, 400.);
    EXPECT_DOUBLE_EQ(decode("105#E803")->value, 100.);
    EXPECT_DOUBLE_EQ(decode("102#1027")->value, 10000.);
}
TEST(Decoder, RejectsTruncationUnknownIDsAndOverflow) {
    Detector d;
    const auto result =
        d.step(100, {"101#FF", "103#00GG", "110#AAAA", "101#FFFF", "105#E903", "101#0000"});
    EXPECT_EQ(result.rejected, 5u);
    ASSERT_EQ(result.readings.size(), 1u);
    EXPECT_DOUBLE_EQ(result.readings.front().value, 0.);
}
TEST(Timer, LastValidFrameSetsDeadline) {
    Detector d;
    d.step(2000, {"101#6603"});
    EXPECT_TRUE(d.step(2499, {"101#FFFF"}).changes.empty());
    const auto r = d.step(2500, {});
    ASSERT_EQ(r.changes.size(), 1u);
    EXPECT_TRUE(r.changes.front().opened);
    EXPECT_EQ(r.changes.front().at, 2500);
    EXPECT_TRUE(d.step(3000, {}).changes.empty());
    EXPECT_FALSE(d.step(7100, {"101#0000"}).changes.at(0).opened);
}
TEST(Timer, LateTickReportsOriginalDeadlineThenRecovery) {
    Detector d(1000);
    d.step(2000, {"101#6603"});
    const auto changes = d.step(7100, {"101#0000"}).changes;
    ASSERT_EQ(changes.size(), 2u);
    EXPECT_EQ(changes[0].at, 3000);
    EXPECT_TRUE(changes[0].opened);
    EXPECT_EQ(changes[1].at, 7100);
    EXPECT_FALSE(changes[1].opened);
}
TEST(Thermal, SustainedHighReadingsAndHysteresis) {
    Detector d;
    for (int ms = 0; ms < 3000; ms += 500)
        EXPECT_TRUE(d.step(ms, {"103#8403"}).changes.empty());
    EXPECT_TRUE(d.step(3000, {"103#8403"}).changes.at(0).opened);
    EXPECT_TRUE(d.step(3500, {"103#5203"}).changes.empty());
    EXPECT_FALSE(d.step(4000, {"103#5103"}).changes.at(0).opened);
}
TEST(Thermal, MissingTemperatureInterruptsDwell) {
    Detector d;
    d.step(10, {"103#8403"});
    EXPECT_TRUE(d.step(4010, {"103#8403"}).changes.empty());
}
