#include "detector.hpp"
#include <condition_variable>
#include <deque>
#include <iostream>
#include <mutex>
#include <sstream>
#include <stdexcept>
#include <thread>
#ifdef __linux__
#include <cerrno>
#include <cstdio>
#include <linux/can.h>
#include <linux/can/raw.h>
#include <net/if.h>
#include <sys/socket.h>
#include <unistd.h>
#endif

using namespace relay;
struct Tick {
    Ms time;
    std::vector<std::string> frames;
};

// A bounded channel applies backpressure to file/pipe producers.
class Channel {
    std::mutex lock_;
    std::condition_variable changed_;
    std::deque<Tick> ticks_;
    bool done_{};

  public:
    void push(Tick tick) {
        std::unique_lock guard(lock_);
        changed_.wait(guard, [&] { return ticks_.size() < 128; });
        ticks_.push_back(std::move(tick));
        changed_.notify_all();
    }
    bool pop(Tick &tick) {
        std::unique_lock guard(lock_);
        changed_.wait(guard, [&] { return !ticks_.empty() || done_; });
        if (ticks_.empty())
            return false;
        tick = std::move(ticks_.front());
        ticks_.pop_front();
        changed_.notify_all();
        return true;
    }
    void finish() {
        std::lock_guard guard(lock_);
        done_ = true;
        changed_.notify_all();
    }
};

#ifdef __linux__
class VirtualCan {
    int fd_ = -1;

  public:
    explicit VirtualCan(const std::string &iface) {
        if (!iface.starts_with("vcan"))
            throw std::runtime_error("Use a virtual vcan interface");
        sockaddr_can addr{};
        addr.can_family = AF_CAN;
        addr.can_ifindex = static_cast<int>(if_nametoindex(iface.c_str()));
        if (!addr.can_ifindex)
            throw std::runtime_error("Virtual CAN interface unavailable");
        fd_ = socket(PF_CAN, SOCK_RAW | SOCK_NONBLOCK, CAN_RAW);
        if (fd_ < 0 || bind(fd_, reinterpret_cast<sockaddr *>(&addr), sizeof(addr)) < 0) {
            if (fd_ >= 0)
                close(fd_);
            throw std::runtime_error("Cannot open SocketCAN");
        }
    }
    ~VirtualCan() { close(fd_); }
    VirtualCan(const VirtualCan &) = delete;
    VirtualCan &operator=(const VirtualCan &) = delete;
    void drain(Tick &tick) {
        can_frame frame{};
        while (tick.frames.size() < 256) {
            auto n = read(fd_, &frame, sizeof(frame));
            if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK))
                break;
            if (n < 0 && errno == EINTR)
                continue;
            if (n < 0)
                throw std::runtime_error("SocketCAN read failed");
            if (n != sizeof(frame) || frame.len != 2 || frame.can_id > CAN_SFF_MASK) {
                tick.frames.emplace_back("invalid");
                continue;
            }
            char text[16];
            std::snprintf(text, sizeof(text), "%03X#%02X%02X", frame.can_id, frame.data[0],
                          frame.data[1]);
            tick.frames.emplace_back(text);
        }
    }
};
#endif

static void report(const Tick &tick, const Result &result) {
    std::ostringstream line;
    line << tick.time << ' ' << result.rejected;
    for (auto &f : tick.frames)
        line << " @" << f;
    for (auto &v : result.readings)
        line << ' ' << v.name << '=' << v.value;
    for (auto &e : result.changes)
        line << ' ' << (e.opened ? '+' : '-') << e.rule << '=' << e.at;
    std::cout << line.str() << std::endl;
}

int main(int argc, char **argv) {
    try {
        Ms timeout = 500;
        std::string device;
        for (int i = 1; i < argc; ++i) {
            std::string flag = argv[i];
            if (flag == "--timeout" && i + 1 < argc)
                timeout = std::stoll(argv[++i]);
            else if (flag == "--interface" && i + 1 < argc)
                device = argv[++i];
            else
                throw std::runtime_error("Options: --interface vcan0 --timeout 500");
        }
        if (timeout < 100 || timeout > 60000)
            throw std::runtime_error("Invalid timeout");
#ifdef __linux__
        std::optional<VirtualCan> bus;
        if (!device.empty())
            bus.emplace(device);
#else
        if (!device.empty())
            throw std::runtime_error("SocketCAN needs Linux");
#endif
        std::cin.tie(nullptr);
        Channel inbox;
        std::exception_ptr error;
        std::thread input([&] {
            try {
                Ms previous = -1;
                for (std::string line; std::getline(std::cin, line);) {
                    std::istringstream data(line);
                    Tick tick{};
                    if (!(data >> tick.time) || tick.time < 0 || tick.time < previous)
                        throw std::runtime_error("Expected monotonic timestamps");
                    previous = tick.time;
#ifdef __linux__
                    if (bus)
                        bus->drain(tick);
                    else
#endif
                    {
                        for (std::string value; data >> value;)
                            tick.frames.push_back(value);
                    }
                    inbox.push(std::move(tick));
                }
            } catch (...) {
                error = std::current_exception();
            }
            inbox.finish();
        });
        Detector detector(timeout);
        Tick tick{};
        while (inbox.pop(tick))
            report(tick, detector.step(tick.time, tick.frames));
        input.join();
        if (error)
            std::rethrow_exception(error);
    } catch (const std::exception &e) {
        std::cerr << "collector: " << e.what() << std::endl;
        return 1;
    }
}
