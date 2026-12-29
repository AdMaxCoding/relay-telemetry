#include "http_metrics.hpp"
#include <iostream>
#include <thread>
#include <vector>

int main() {
    relay::HttpMetrics metrics;
    std::vector<std::thread> workers;
    for (int i = 0; i < 4; ++i) {
        workers.emplace_back([&]() {
            for (int j = 0; j < 100; ++j)
                metrics.completed(relay::HttpMetrics::Clock::now(), j == 0 ? 503 : 200);
        });
    }
    for (auto &worker : workers)
        worker.join();
    const auto data = metrics.json(2);
    std::cout << data << '\n';
    return data.starts_with(R"({"requests":400,"errors":4,"queue_depth":2,)") ? 0 : 1;
}
