// AlphaZero型の方策・価値ネットワークの推論（CPU、C++ だけで動く）。
//
// 学習は PyTorch（python/dobutsu/rl/net.py）で行い、python -m dobutsu.rl.export で重みを書き出す。
// ここではその重みを読み、同じ計算をする。PyTorch がない環境（ブラウザの WebAssembly、ローカル版のサーバー）で
// 学習したAIを動かすために使う。
//
// BatchNorm は、書き出すときに直前の畳み込みの重みとバイアスに畳み込んである（推論では
// y = γ(x−μ)/√(σ²+ε) + β は1次式なので、畳み込みの w と b に吸収できる）。そのため、ここには BatchNorm の計算はない。
//
// 重みファイルの形式（リトルエンディアン）:
//   "DAZ1"（4バイト）
//   int32 × 11: dtype（1=float16, 2=float32）, game（0=動物将棋, 1=京都将棋）, planes, rows, cols, num_actions,
//               channels, blocks, policy_channels, value_channels, value_hidden
//   テンソル（この順）: stem.w, stem.b, ブロックごとに c1.w, c1.b, c2.w, c2.b,
//                      p_conv.w, p_conv.b, p_fc.w, p_fc.b, v_conv.w, v_conv.b, v_fc1.w, v_fc1.b, v_fc2.w, v_fc2.b
//   畳み込みの w は PyTorch と同じ (out, in, kh, kw)、全結合の w は (out, in) の並び
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <stdexcept>
#include <string>
#include <vector>

namespace rl {

struct NetShape {
  int game = 0;
  int planes = 0, rows = 0, cols = 0, num_actions = 0;
  int channels = 0, blocks = 0, policy_channels = 0, value_channels = 0, value_hidden = 0;
  int cells() const { return rows * cols; }
};

class PolicyValueNet {
 public:
  // 重みファイルの中身（バイト列）から作る
  static PolicyValueNet from_bytes(const void* data, size_t size) {
    Reader r{static_cast<const uint8_t*>(data), size, 0};
    if (size < 4 || std::memcmp(data, "DAZ1", 4) != 0) throw std::runtime_error("not a DAZ1 weight file");
    r.pos = 4;
    PolicyValueNet net;
    NetShape& s = net.shape_;
    const int dtype = r.i32();
    s.game = r.i32();
    s.planes = r.i32();
    s.rows = r.i32();
    s.cols = r.i32();
    s.num_actions = r.i32();
    s.channels = r.i32();
    s.blocks = r.i32();
    s.policy_channels = r.i32();
    s.value_channels = r.i32();
    s.value_hidden = r.i32();
    if (dtype != 1 && dtype != 2) throw std::runtime_error("unknown dtype in weight file");
    if (s.rows <= 0 || s.cols <= 0 || s.channels <= 0 || s.blocks < 0 || s.rows * s.cols > 64)
      throw std::runtime_error("bad shape in weight file");
    r.half = dtype == 1;
    const int C = s.channels, cells = s.cells();
    net.stem_ = r.conv(s.planes, C, 3);
    for (int b = 0; b < s.blocks; ++b) {
      Conv c1 = r.conv(C, C, 3);
      Conv c2 = r.conv(C, C, 3);
      net.body_.push_back({std::move(c1), std::move(c2)});
    }
    net.p_conv_ = r.conv(C, s.policy_channels, 1);
    net.p_fc_ = r.linear(s.policy_channels * cells, s.num_actions);
    net.v_conv_ = r.conv(C, s.value_channels, 1);
    net.v_fc1_ = r.linear(s.value_channels * cells, s.value_hidden);
    net.v_fc2_ = r.linear(s.value_hidden, 1);
    if (r.pos != size) throw std::runtime_error("weight file size does not match its shape");
    net.build_im2col();
    return net;
  }

  const NetShape& shape() const { return shape_; }

  // 1局面ぶん: obs（planes × rows × cols）から、logits（num_actions）と価値（手番側から見て -1〜1）を求める
  void forward(const float* obs, float* logits, float* value) const {
    const NetShape& s = shape_;
    const int C = s.channels, cells = s.cells();
    std::vector<float>& x = buf_x_;
    std::vector<float>& y = buf_y_;
    std::vector<float>& t = buf_t_;
    x.resize(size_t(C) * cells);
    y.resize(size_t(C) * cells);
    t.resize(size_t(C) * cells);
    conv3x3(stem_, obs, x.data(), true);
    for (const auto& blk : body_) {
      conv3x3(blk.first, x.data(), t.data(), true);
      conv3x3(blk.second, t.data(), y.data(), false);
      for (size_t i = 0; i < x.size(); ++i) x[i] = std::max(0.0f, x[i] + y[i]);  // 残差を足して ReLU
    }
    // 方策ヘッド
    std::vector<float>& p = buf_p_;
    p.resize(size_t(s.policy_channels) * cells);
    conv1x1(p_conv_, x.data(), p.data());
    linear(p_fc_, p.data(), logits, false);
    // 価値ヘッド
    std::vector<float>& v = buf_v_;
    v.resize(size_t(s.value_channels) * cells);
    conv1x1(v_conv_, x.data(), v.data());
    std::vector<float>& h = buf_h_;
    h.resize(s.value_hidden);
    linear(v_fc1_, v.data(), h.data(), true);
    float out = 0.0f;
    linear(v_fc2_, h.data(), &out, false);
    *value = std::tanh(out);
  }

  // n 局面ぶん（obs: n × planes × rows × cols）
  void forward_batch(const float* obs, int n, float* logits, float* values) const {
    const size_t in = size_t(shape_.planes) * shape_.cells();
    for (int i = 0; i < n; ++i) forward(obs + i * in, logits + size_t(i) * shape_.num_actions, values + i);
  }

 private:
  struct Conv {
    int in = 0, out = 0, k = 0;
    std::vector<float> w;  // (out, in, k, k)
    std::vector<float> b;  // (out)
  };
  struct Linear {
    int in = 0, out = 0;
    std::vector<float> w;  // (out, in)
    std::vector<float> b;
  };

  struct Reader {
    const uint8_t* p;
    size_t size;
    size_t pos;
    bool half = false;

    int32_t i32() {
      need(4);
      uint32_t v = uint32_t(p[pos]) | uint32_t(p[pos + 1]) << 8 | uint32_t(p[pos + 2]) << 16 | uint32_t(p[pos + 3]) << 24;
      pos += 4;
      return int32_t(v);
    }
    void need(size_t n) const {
      if (pos + n > size) throw std::runtime_error("weight file is truncated");
    }
    std::vector<float> floats(size_t n) {
      std::vector<float> out(n);
      if (half) {
        need(n * 2);
        for (size_t i = 0; i < n; ++i) out[i] = half_to_float(uint16_t(p[pos + 2 * i] | p[pos + 2 * i + 1] << 8));
        pos += n * 2;
      } else {
        need(n * 4);
        for (size_t i = 0; i < n; ++i) {
          uint32_t v = uint32_t(p[pos]) | uint32_t(p[pos + 1]) << 8 | uint32_t(p[pos + 2]) << 16 | uint32_t(p[pos + 3]) << 24;
          std::memcpy(&out[i], &v, 4);
          pos += 4;
        }
      }
      return out;
    }
    Conv conv(int in, int out, int k) {
      Conv c;
      c.in = in;
      c.out = out;
      c.k = k;
      c.w = floats(size_t(out) * in * k * k);
      c.b = floats(out);
      return c;
    }
    Linear linear(int in, int out) {
      Linear l;
      l.in = in;
      l.out = out;
      l.w = floats(size_t(out) * in);
      l.b = floats(out);
      return l;
    }
  };

  // IEEE 754 半精度（16ビット）→ 単精度
  static float half_to_float(uint16_t h) {
    const uint32_t sign = uint32_t(h & 0x8000) << 16;
    uint32_t exp = (h >> 10) & 0x1F;
    uint32_t mant = h & 0x3FF;
    uint32_t bits;
    if (exp == 0) {
      if (mant == 0) {
        bits = sign;
      } else {  // 非正規化数
        exp = 127 - 15 + 1;
        while (!(mant & 0x400)) {
          mant <<= 1;
          --exp;
        }
        bits = sign | (exp << 23) | ((mant & 0x3FF) << 13);
      }
    } else if (exp == 31) {
      bits = sign | 0x7F800000u | (mant << 13);
    } else {
      bits = sign | ((exp + 127 - 15) << 23) | (mant << 13);
    }
    float f;
    std::memcpy(&f, &bits, 4);
    return f;
  }

  // 3×3 の畳み込み（ゼロ詰め）の入力の並べ替え表: (ky*3+kx) と出力マス → 入力マス（盤の外は -1）
  void build_im2col() {
    const int R = shape_.rows, Cc = shape_.cols, cells = R * Cc;
    src_.assign(size_t(9) * cells, -1);
    for (int ky = 0; ky < 3; ++ky)
      for (int kx = 0; kx < 3; ++kx)
        for (int r = 0; r < R; ++r)
          for (int c = 0; c < Cc; ++c) {
            const int rr = r + ky - 1, cc = c + kx - 1;
            if (rr >= 0 && rr < R && cc >= 0 && cc < Cc) src_[size_t(ky * 3 + kx) * cells + r * Cc + c] = rr * Cc + cc;
          }
  }

  // 3×3 の畳み込み。入力を「(入力チャンネル, ky, kx) × マス」の行列に並べ替え（im2col）、
  // 出力チャンネルごとに「重み × その行」をマスの数ぶんの配列に足し込む（内側のループはマスについての積和なので、SIMD にしやすい）
  void conv3x3(const Conv& cv, const float* in, float* out, bool relu) const {
    const int cells = shape_.cells();
    const int K = cv.in * 9;
    std::vector<float>& col = buf_col_;
    col.resize(size_t(K) * cells);
    for (int i = 0; i < cv.in; ++i) {
      const float* x = in + size_t(i) * cells;
      for (int k = 0; k < 9; ++k) {
        float* dst = col.data() + size_t(i * 9 + k) * cells;
        const int* s = src_.data() + size_t(k) * cells;
        for (int j = 0; j < cells; ++j) dst[j] = s[j] >= 0 ? x[s[j]] : 0.0f;
      }
    }
    float acc[64];
    for (int o = 0; o < cv.out; ++o) {
      std::fill(acc, acc + cells, cv.b[o]);
      const float* w = cv.w.data() + size_t(o) * K;
      for (int k = 0; k < K; ++k) {
        const float wk = w[k];
        const float* c = col.data() + size_t(k) * cells;
        for (int j = 0; j < cells; ++j) acc[j] += wk * c[j];
      }
      float* dst = out + size_t(o) * cells;
      for (int j = 0; j < cells; ++j) dst[j] = relu ? std::max(0.0f, acc[j]) : acc[j];
    }
  }

  // 1×1 の畳み込み＋ReLU（ヘッドの入り口。BatchNorm は畳み込み済み）
  void conv1x1(const Conv& cv, const float* in, float* out) const {
    const int cells = shape_.cells();
    float acc[64];
    for (int o = 0; o < cv.out; ++o) {
      std::fill(acc, acc + cells, cv.b[o]);
      const float* w = cv.w.data() + size_t(o) * cv.in;
      for (int i = 0; i < cv.in; ++i) {
        const float wi = w[i];
        const float* x = in + size_t(i) * cells;
        for (int j = 0; j < cells; ++j) acc[j] += wi * x[j];
      }
      float* dst = out + size_t(o) * cells;
      for (int j = 0; j < cells; ++j) dst[j] = std::max(0.0f, acc[j]);
    }
  }

  static void linear(const Linear& l, const float* in, float* out, bool relu) {
    for (int o = 0; o < l.out; ++o) {
      const float* w = l.w.data() + size_t(o) * l.in;
      float s = l.b[o];
      for (int i = 0; i < l.in; ++i) s += w[i] * in[i];
      out[o] = relu ? std::max(0.0f, s) : s;
    }
  }

  NetShape shape_;
  Conv stem_;
  std::vector<std::pair<Conv, Conv>> body_;
  Conv p_conv_, v_conv_;
  Linear p_fc_, v_fc1_, v_fc2_;
  std::vector<int> src_;
  // 計算用の作業領域（1つのネットを複数のスレッドから同時に使わないこと）
  mutable std::vector<float> buf_x_, buf_y_, buf_t_, buf_p_, buf_v_, buf_h_, buf_col_;
};

}  // namespace rl
