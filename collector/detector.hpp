#pragma once
#include <charconv>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace relay {
using Ms = std::int64_t;

struct Reading {
    std::string_view name;
    double value;
};

inline int hex(std::string_view token) {
    if (token.empty() || token.front() == '-')
        return -1;
    int result{};
    auto [end, error] = std::from_chars(token.data(), token.data() + token.size(), result, 16);
    return error == std::errc{} && end == token.data() + token.size() && result >= 0 ? result : -1;
}

// Project-specific Classical CAN layout: standard identifier, two little-endian bytes.
inline std::optional<Reading> decode(std::string_view frame) {
    if (frame.size() != 8 || frame[3] != '#')
        return {};
    int id = hex(frame.substr(0, 3)), lo = hex(frame.substr(4, 2)), hi = hex(frame.substr(6, 2));
    if (lo < 0 || hi < 0)
        return {};
    int value = lo | (hi << 8);
    switch (id) {
    case 0x101:
        if (value <= 3500)
            return Reading{"speed_kmh", value / 10.};
        break;
    case 0x102:
        if (value <= 25000)
            return Reading{"motor_rpm", double(value)};
        break;
    case 0x103:
        if (value >= 32768)
            value -= 65536;
        if (value >= -600 && value <= 2000)
            return Reading{"temp_c", value / 10.};
        break;
    case 0x104:
        if (value <= 10000)
            return Reading{"voltage_v", value / 10.};
        break;
    case 0x105:
        if (value <= 1000)
            return Reading{"charge_pct", value / 10.};
        break;
    }
    return {};
}

struct Change {
    std::string_view rule;
    bool opened;
    Ms at;
};
struct Result {
    std::vector<Reading> readings;
    std::vector<Change> changes;
    unsigned rejected{};
};

// Event time is relative to the run. Supplying it explicitly makes replay deterministic.
class Detector {
    const Ms timeout_;
    std::optional<Ms> speed_, high_since_, temp_;
    bool stale_{}, hot_{};

  public:
    explicit Detector(Ms timeout = 500) : timeout_(timeout) {}
    Result step(Ms now, const std::vector<std::string> &frames) {
        Result out;
        // Run deadlines even on empty ticks, before accepting a recovery frame.
        if (!stale_ && speed_ && now - *speed_ >= timeout_) {
            stale_ = true;
            out.changes.push_back({"speed_stale", true, *speed_ + timeout_});
        }
        if (temp_ && now - *temp_ > 850)
            high_since_.reset();
        for (const auto &frame : frames) {
            auto reading = decode(frame);
            if (!reading) {
                ++out.rejected;
                continue;
            }
            out.readings.push_back(*reading);
            if (reading->name == "speed_kmh") {
                if (stale_)
                    out.changes.push_back({"speed_stale", false, now});
                speed_ = now;
                stale_ = false;
            } else if (reading->name == "temp_c") {
                temp_ = now;
                if (reading->value >= 90) {
                    if (!high_since_)
                        high_since_ = now;
                    if (!hot_ && now - *high_since_ >= 3000) {
                        hot_ = true;
                        out.changes.push_back({"overheat", true, now});
                    }
                } else {
                    high_since_.reset();
                    if (hot_ && reading->value < 85) {
                        hot_ = false;
                        out.changes.push_back({"overheat", false, now});
                    }
                }
            }
        }
        return out;
    }
};
} // namespace relay
