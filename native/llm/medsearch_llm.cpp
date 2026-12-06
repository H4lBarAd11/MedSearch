// MedSearch — the built-in model inside the app, where no other program may be started (iPhone, iPad).
// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
// A few plain calls over llama.cpp, for Python's ctypes: no structs cross, so llama.cpp's own may change.
#include "llama.h"

// llama_decode and llama_batch_get_one are marked old, but their successor (llama_batch_ext) can't yet give
// back what a batch computed: until it can, these.
#pragma clang diagnostic ignored "-Wdeprecated-declarations"

#include <atomic>
#include <chrono>
#include <cstring>
#include <string>
#include <thread>
#include <vector>

namespace {

struct Model {
    llama_model *model = nullptr;
    llama_context *ctx = nullptr;
    const llama_vocab *vocab = nullptr;
    std::atomic<bool> stop{false};
};

// Set while the app is in the background, where iOS refuses work on the GPU: the model waits before its next
// step, the step already sent finishing, and goes on from there when the app is back.
std::atomic<bool> paused{false};
std::atomic<int> writing{0};      // answers being written now

struct Writing {
    Writing() { ++writing; }
    ~Writing() { --writing; }
};

// False if stopped while waiting.
bool wait_while_paused(const Model *m) {
    while (paused.load() && !m->stop.load()) std::this_thread::sleep_for(std::chrono::milliseconds(50));
    return !m->stop.load();
}

void say(char *err, int len, const std::string &text) {
    if (err && len > 0) {
        std::strncpy(err, text.c_str(), len - 1);
        err[len - 1] = 0;
    }
}

// The bytes of `s` up to the last whole UTF-8 character: a token can end inside one.
size_t whole(const std::string &s) {
    size_t i = s.size(), back = 0;
    while (i > 0 && back < 4) {
        unsigned char c = s[i - 1];
        if ((c & 0xC0) != 0x80) {                      // a lead byte, or ASCII
            size_t need = c < 0x80 ? 1 : (c >> 5) == 0x6 ? 2 : (c >> 4) == 0xE ? 3 : (c >> 3) == 0x1E ? 4 : 1;
            return back + 1 >= need ? s.size() : i - 1;
        }
        --i;
        ++back;
    }
    return s.size();
}

std::vector<llama_token> tokens_of(const llama_vocab *vocab, const char *text) {
    int n = (int)std::strlen(text);
    std::vector<llama_token> out(n + 8);
    int got = llama_tokenize(vocab, text, n, out.data(), (int)out.size(), true, true);
    if (got < 0) {
        out.resize(-got);
        got = llama_tokenize(vocab, text, n, out.data(), (int)out.size(), true, true);
    }
    out.resize(got < 0 ? 0 : got);
    return out;
}

void quiet(ggml_log_level, const char *, void *) {}

}  // namespace

extern "C" {

typedef int (*ms_piece_fn)(const char *piece, void *user);   // nonzero stops

void *ms_load(const char *path, int n_ctx, int on_gpu, char *err, int errlen) {
    static bool started = false;
    if (!started) {
        llama_log_set(quiet, nullptr);
        llama_backend_init();
        started = true;
    }
    auto mp = llama_model_default_params();
    mp.n_gpu_layers = on_gpu ? -1 : 0;
    llama_model *model = llama_model_load_from_file(path, mp);
    if (!model) {
        say(err, errlen, "The model file couldn't be read.");
        return nullptr;
    }
    auto cp = llama_context_default_params();
    cp.n_ctx = n_ctx;
    cp.n_batch = 2048;
    cp.flash_attn_type = LLAMA_FLASH_ATTN_TYPE_AUTO;
    llama_context *ctx = llama_init_from_model(model, cp);
    if (!ctx) {
        llama_model_free(model);
        say(err, errlen, "There isn't enough memory for this model.");
        return nullptr;
    }
    auto *m = new Model;
    m->model = model;
    m->ctx = ctx;
    m->vocab = llama_model_get_vocab(model);
    return m;
}

int ms_n_ctx(void *h) { return h ? (int)llama_n_ctx(static_cast<Model *>(h)->ctx) : 0; }

int ms_count(void *h, const char *text) {
    return h ? (int)tokens_of(static_cast<Model *>(h)->vocab, text).size() : -1;
}

// The chat template the model's makers wrote; its length, or -1 without one.
int ms_template(void *h, char *out, int outlen) {
    if (!h) return -1;
    const char *t = llama_model_chat_template(static_cast<Model *>(h)->model, nullptr);
    if (!t) return -1;
    int n = (int)std::strlen(t);
    if (out && outlen > n) std::memcpy(out, t, n + 1);
    return n;
}

void ms_cancel(void *h) {
    if (h) static_cast<Model *>(h)->stop = true;
}

// Called by the app itself (not Python) as it leaves the screen and comes back.
void ms_pause(int on) { paused = on != 0; }
// Whether the built-in model is writing: the app says so on the lock screen.
int ms_writing(void) { return writing.load(); }

// 0 when done; 1 when the text is longer than the model reads at once; -1 on another failure.
int ms_generate(void *h, const char *prompt, int max_tokens, float temp, int top_k, float top_p, float min_p,
                unsigned seed, ms_piece_fn piece, void *user, int *n_prompt, int *n_out, char *err, int errlen) {
    auto *m = static_cast<Model *>(h);
    if (!m) return -1;
    Writing busy;
    m->stop = false;
    *n_prompt = *n_out = 0;
    std::vector<llama_token> toks = tokens_of(m->vocab, prompt);
    int room = (int)llama_n_ctx(m->ctx);
    *n_prompt = (int)toks.size();
    if (toks.empty() || (int)toks.size() + max_tokens > room) {
        say(err, errlen, "too long");
        return 1;
    }
    llama_memory_clear(llama_get_memory(m->ctx), true);
    for (size_t i = 0; i < toks.size(); i += 2048) {
        int n = (int)std::min<size_t>(2048, toks.size() - i);
        if (!wait_while_paused(m)) return 0;
        if (llama_decode(m->ctx, llama_batch_get_one(toks.data() + i, n)) != 0) {
            say(err, errlen, "The model couldn't read the text.");
            return -1;
        }
        if (m->stop) return 0;
    }
    // llama-server's defaults, so answers read as they do on a computer.
    llama_sampler *s = llama_sampler_chain_init(llama_sampler_chain_default_params());
    llama_sampler_chain_add(s, llama_sampler_init_top_k(top_k));
    llama_sampler_chain_add(s, llama_sampler_init_top_p(top_p, 1));
    llama_sampler_chain_add(s, llama_sampler_init_min_p(min_p, 1));
    llama_sampler_chain_add(s, llama_sampler_init_temp(temp));
    llama_sampler_chain_add(s, llama_sampler_init_dist(seed));
    std::string pending;
    int result = 0;
    for (int i = 0; i < max_tokens && !m->stop; ++i) {
        llama_token t = llama_sampler_sample(s, m->ctx, -1);
        if (llama_vocab_is_eog(m->vocab, t)) break;
        char buf[256];
        int n = llama_token_to_piece(m->vocab, t, buf, sizeof buf, 0, false);
        if (n > 0) pending.append(buf, n);
        ++*n_out;
        size_t cut = whole(pending);
        if (cut > 0) {
            std::string out = pending.substr(0, cut);
            pending.erase(0, cut);
            if (piece(out.c_str(), user)) break;
        }
        if (!wait_while_paused(m)) break;
        if (llama_decode(m->ctx, llama_batch_get_one(&t, 1)) != 0) {
            say(err, errlen, "The model stopped while writing.");
            result = -1;
            break;
        }
    }
    if (result == 0 && !pending.empty()) piece(pending.c_str(), user);
    llama_sampler_free(s);
    return result;
}

void ms_free(void *h) {
    auto *m = static_cast<Model *>(h);
    if (!m) return;
    llama_free(m->ctx);
    llama_model_free(m->model);
    delete m;
}

}  // extern "C"
