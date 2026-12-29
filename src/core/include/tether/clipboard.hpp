#pragma once

#include "tether/event_loop.hpp"
#include <algorithm>
#include <cerrno>
#include <fcntl.h>
#include <functional>
#include <map>
#include <memory>
#include <string>
#include <tether/log.hpp>
#include <thread>
#include <unistd.h>
#include <vector>
#include <wayland-client.h>

namespace tether {

    inline constexpr const char* CLIPBOARD_IMAGE_MIME = "image/png";
    // Offered beside the text by password managers, browsers and `wl-copy --sensitive` to mark a secret.
    inline constexpr const char* CLIPBOARD_SECRET_MIME = "x-kde-passwordManagerHint";

    // MIME type to read from a selection offer. Text wins over an image.
    // Empty when nothing usable is offered, or when the selection is marked secret.
    inline std::string pick_clipboard_mime(const std::vector<std::string>& offered) {
        static const std::vector<std::string> priorities = {"text/plain;charset=utf-8",
                                                            "text/plain;charset=UTF-8",
                                                            "UTF8_STRING",
                                                            "text/plain;charset=utf8",
                                                            "text/plain",
                                                            "TEXT",
                                                            "STRING",
                                                            CLIPBOARD_IMAGE_MIME};
        if (std::find(offered.begin(), offered.end(), CLIPBOARD_SECRET_MIME) != offered.end())
            return {};
        for (const auto& p : priorities) {
            for (const auto& m : offered) {
                if (m == p)
                    return m;
            }
        }
        return {};
    }

    // One selection can have several representations. Aliases and in-flight
    // writes retain the same bytes when a new selection replaces this one.
    using ClipboardFormats = std::vector<std::pair<std::string, std::shared_ptr<const std::string>>>;

    inline void add_clipboard_text(ClipboardFormats& formats, std::shared_ptr<const std::string> text) {
        for (const auto* mime : {"text/plain;charset=utf-8", "text/plain", "UTF8_STRING", "TEXT", "STRING"})
            formats.emplace_back(mime, text);
    }

    // Clipboard access needs a data-control protocol. wlroots compositors expose
    // zwlr_data_control_v1, KWin exposes ext_data_control_v1. Both have the
    // exact same shape, so the implementation is reused.
    class ClipboardManager {
    public:
        virtual ~ClipboardManager() = default;

        // Callback for native clipboard updates: selection bytes and the MIME type read.
        // An empty selection reports ("", "").
        virtual void set_update_callback(std::function<void(const std::string&, const std::string&)> cb) = 0;

        // Push text from Tether network to the native clipboard
        void copy(const std::string& text) {
            ClipboardFormats formats;
            add_clipboard_text(formats, std::make_shared<const std::string>(text));
            copy_formats(std::move(formats));
        }
        // Push PNG bytes from Tether network to the native clipboard
        void copy_image(const std::string& png) {
            copy_formats({{CLIPBOARD_IMAGE_MIME, std::make_shared<const std::string>(png)}});
        }
        virtual void copy_formats(ClipboardFormats formats) = 0;
    };

    template <typename Manager, typename Device, typename Offer, typename Source>
    class DataControlClipboard final : public ClipboardManager {
    public:
        DataControlClipboard(Manager* manager, wl_proxy* seat, EpollEventLoop& loop, wl_display* display)
            : manager_(manager), loop_(loop), display_(display) {

            device_ = std::make_unique<Device>(manager_->sendGetDataDevice(seat));

            device_->setDataOffer([this](Device*, wl_proxy* offer_proxy) {
                auto offer = std::make_unique<Offer>(offer_proxy);

                if (offers_.size() > 5)
                    offers_.erase(offers_.begin());

                offer->setOffer([this, offer_proxy](Offer*, const char* mime_type) {
                    offers_[offer_proxy].mimes.push_back(mime_type);
                });

                offers_[offer_proxy].offer = std::move(offer);
            });

            device_->setSelection([this](Device*, wl_proxy* offer_proxy) { on_selection(offer_proxy); });
        }

        ~DataControlClipboard() override {
            for (auto const& [fd, _] : pending_reads_) {
                loop_.removeFd(fd);
                close(fd);
            }
            source_.reset(); // before the device that owns the selection
            if (device_) {
                device_->sendDestroy();
            }
        }

        void set_update_callback(std::function<void(const std::string&, const std::string&)> cb) override {
            cb_ = std::move(cb);
        }

        void copy_formats(ClipboardFormats formats) override {
            auto source = std::make_unique<Source>(manager_->sendCreateDataSource());
            for (const auto& [mime, _] : formats)
                source->sendOffer(mime.c_str());

            source->setSend([formats = std::move(formats)](Source*, const char* mime, int32_t fd) {
                auto match =
                    std::find_if(formats.begin(), formats.end(), [mime](const auto& f) { return f.first == mime; });
                if (match == formats.end()) {
                    close(fd);
                    return;
                }
                auto data_to_send = match->second;
                // detached write thread: touches no manager state
                std::thread([data_to_send, fd]() {
                    // a pipe takes large payloads in pieces
                    for (size_t off = 0; off < data_to_send->size();) {
                        ssize_t n = write(fd, data_to_send->data() + off, data_to_send->size() - off);
                        if (n < 0 && errno == EINTR)
                            continue;
                        if (n <= 0) {
                            debug::log(ERR, "clipboard write error\n");
                            break;
                        }
                        off += static_cast<size_t>(n);
                    }
                    close(fd);
                }).detach();
            });

            // compositor cancels our source when something else takes the selection.
            source->setCancelled([this](Source* s) {
                if (source_.get() == s)
                    source_.reset();
            });

            device_->sendSetSelection(source.get());
            source_ = std::move(source);
        }

    private:
        struct PendingOffer {
            std::unique_ptr<Offer> offer;
            std::vector<std::string> mimes;
        };

        void on_selection(wl_proxy* offer_proxy) {
            if (!offer_proxy) {
                offers_.clear();
                if (cb_)
                    cb_("", "");
                return;
            }

            auto it = offers_.find(offer_proxy);
            if (it == offers_.end())
                return;

            const std::string best_mime = pick_clipboard_mime(it->second.mimes);
            if (best_mime.empty())
                return;

            int pipefs[2];
            if (pipe(pipefs) < 0)
                return;

            // non-blocking read end for the event loop
            fcntl(pipefs[0], F_SETFL, O_NONBLOCK);

            it->second.offer->sendReceive(best_mime.c_str(), pipefs[1]);
            close(pipefs[1]);
            wl_display_flush(display_);

            // Cleanup: remove all other offers as this one is now the active selection
            auto active = offers_.extract(it);
            offers_.clear();
            offers_.insert(std::move(active));

            const bool is_image = best_mime == CLIPBOARD_IMAGE_MIME;
            loop_.addFd(pipefs[0], [this, best_mime, is_image](int fd) {
                char buf[65536];
                ssize_t n = read(fd, buf, sizeof(buf));
                if (n > 0) {
                    pending_reads_[fd].append(buf, n);
                } else if (n == 0 || (n < 0 && errno != EAGAIN)) {
                    // Done reading or error
                    std::string result = std::move(pending_reads_[fd]);
                    pending_reads_.erase(fd);
                    loop_.removeFd(fd);
                    close(fd);
                    if (n < 0 && is_image)
                        return; // a truncated PNG is useless

                    // trim trailing nulls and whitespace; image bytes stay intact
                    while (!is_image && !result.empty() &&
                           (result.back() == '\0' || isspace(static_cast<unsigned char>(result.back())))) {
                        result.pop_back();
                    }

                    if (cb_) {
                        cb_(result, best_mime);
                    }
                }
            });
        }

        Manager* manager_;
        EpollEventLoop& loop_;
        wl_display* display_;
        std::unique_ptr<Device> device_;
        std::unique_ptr<Source> source_;

        std::function<void(const std::string&, const std::string&)> cb_;
        std::map<wl_proxy*, PendingOffer> offers_;
        std::map<int, std::string> pending_reads_;
    };

} // namespace tether
