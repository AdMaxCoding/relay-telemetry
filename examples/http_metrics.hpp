#pragma once

#include <chrono>
#include <cstddef>
#include <cstdint>
#include <locale>
#include <mutex>
#include <sstream>
#include <string>

namespace relay {
// One shared instance per server. Never hold a server queue lock while calling this adapter.
class HttpMetrics {
  public:
    using Clock = std::chrono::steady_clock;

    // Call once per completed request, excluding scrapes of the metrics endpoint.
    void completed(Clock::time_point start, int status) {
        const double ms = std::chrono::duration<double, std::milli>(Clock::now() - start).count();
        std::lock_guard lock(mutex_);
        ++requests_;
        if (status >= 500 && status < 600)
            ++errors_;
        latency_ = requests_ == 1 ? ms : latency_ * .8 + ms * .2;
    }

    // Pass a thread-safe snapshot of the worker queue size.
    std::string json(std::size_t queue_depth) const {
        std::lock_guard lock(mutex_);
        std::ostringstream out;
        out.imbue(std::locale::classic());
        out << R"({"requests":)" << requests_ << R"(,"errors":)" << errors_ << R"(,"queue_depth":)"
            << queue_depth << R"(,"latency_ms":)" << latency_ << "}";
        return out.str();
    }

  private:
    mutable std::mutex mutex_;
    std::uint64_t requests_{};
    std::uint64_t errors_{};
    double latency_{};
};
} // namespace relay
