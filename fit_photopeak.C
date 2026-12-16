// Fit the Cs-137 photopeak in the Siphra_sum spectrum and compute the energy resolution R = FWHM / centroid.
// Stand-alone: reads the CSV directly (column looked up by header name) and writes no files.
//
// Model (counts per 1-ADC bin):
//   f(x) = A*exp(-(x-mu)^2/(2 sigma^2))            photopeak
//        + S*0.5*erfc((x-mu)/(sqrt(2) sigma))       step: scattered/Compton continuum ending under the peak
//        + B                                        flat background
//
// Canvases (live only; save them yourself, e.g. c_photopeak_fit->SaveAs("fit.pdf")):
//   c_photopeak_fit  zoom on the peak: data, fit, components, pulls
//   c_full_spectrum  full 0-4095 ADC spectrum (linear) with the same fit and components overlaid
//
// Usage:
//   Interactive (draws, leaves you at the prompt):  root -l fit_photopeak.C
//   Batch:                                          root -l -b -q fit_photopeak.C
//   Re-running in the same session: call  fit_photopeak()  again (or use  .x fit_photopeak.C+ ).
//   A second plain  .x fit_photopeak.C  crashes inside cling when it unloads the old macro code.
//   Other input:  fit_photopeak("other.csv")  (histogram range is fixed to the 12-bit 0-4095 ADC scale)
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#include "TCanvas.h"
#include "TF1.h"
#include "TFitResult.h"
#include "TGraphErrors.h"
#include "TH1D.h"
#include "TLegend.h"
#include "TLine.h"
#include "TMath.h"
#include "TPad.h"
#include "TPaveText.h"
#include "TROOT.h"
#include "TStyle.h"

namespace pp {

const double kFWHM = 2.0 * std::sqrt(2.0 * std::log(2.0));  // 2.3548

// Parameter order: 0 A, 1 mu, 2 sigma, 3 S, 4 B
// Defined as TFormula strings rather than C++ functions in this macro: TF1s that point to macro
// functions make cling crash when the macro is re-run (.x) in the same session, because the
// re-run unloads the old code those TF1s still point to.
const char* kGausExpr  = "[0]*exp(-0.5*((x-[1])/[2])^2) + 0*[3] + 0*[4]";  // 0*[i]: keep all 5 params, same indices
const char* kStepExpr  = "0*[0] + [3]*0.5*TMath::Erfc((x-[1])/(sqrt(2.)*[2])) + [4]";
const char* kModelExpr = "[0]*exp(-0.5*((x-[1])/[2])^2) + [3]*0.5*TMath::Erfc((x-[1])/(sqrt(2.)*[2])) + [4]";

struct Result {
  int status = -1;
  double mu = 0, emu = 0, sigma = 0, esigma = 0, cov = 0;
  double R = 0, eR = 0;          // fractional resolution
  double chi2 = 0; int ndf = 0;  // Baker-Cousins likelihood chi2
  std::vector<double> par;
};

double MeanContent(TH1* h, double lo, double hi)
{
  int b1 = h->FindBin(lo), b2 = h->FindBin(hi);
  if (b2 < b1) std::swap(b1, b2);
  double s = 0; int n = 0;
  for (int b = b1; b <= b2; ++b) { s += h->GetBinContent(b); ++n; }
  return n ? s / n : 0;
}

// Fit h over [lo, hi] starting from p0 (parameters expressed per 1-ADC bin; scaled by bin width here).
Result DoFit(TH1* h, double lo, double hi, const std::vector<double>& p0, TF1** keep = nullptr)
{
  const double w = h->GetBinWidth(1);
  static int counter = 0;
  TF1* f = new TF1(Form("f_pp_tmp%d", counter++), kModelExpr, lo, hi);
  f->SetParNames("A", "mu", "sigma", "S", "B");
  f->SetParameters(p0[0] * w, p0[1], p0[2], p0[3] * w, p0[4] * w);
  f->SetParLimits(0, 0, 10 * p0[0] * w + 10);
  f->SetParLimits(1, p0[1] - 3 * p0[2], p0[1] + 3 * p0[2]);
  f->SetParLimits(2, 0.1 * p0[2], 5 * p0[2]);
  f->SetParLimits(3, 0, 10 * (p0[3] + 1) * w + 10);
  f->SetParLimits(4, 0, 10 * (p0[4] + 1) * w + 10);
  f->SetNpx(1000);

  Result r;
  TFitResultPtr fr = h->Fit(f, "LSRQN0");
  r.status = fr;
  if (r.status != 0 && r.status != 4000) { if (keep) *keep = f; else delete f; return r; }  // 4000 = MINOS-ok code, not used
  r.par = {f->GetParameter(0) / w, f->GetParameter(1), f->GetParameter(2), f->GetParameter(3) / w, f->GetParameter(4) / w};
  r.mu = f->GetParameter(1);    r.emu = f->GetParError(1);
  r.sigma = f->GetParameter(2); r.esigma = f->GetParError(2);
  r.cov = fr->CovMatrix(1, 2);
  r.R = kFWHM * r.sigma / r.mu;
  const double rel2 = std::pow(r.esigma / r.sigma, 2) + std::pow(r.emu / r.mu, 2) - 2 * r.cov / (r.sigma * r.mu);
  r.eR = r.R * std::sqrt(std::max(rel2, 0.0));

  // Baker-Cousins chi2 for Poisson data: 2*sum(f - n + n ln(n/f))
  int b1 = h->FindBin(lo), b2 = h->FindBin(hi), nb = 0;
  for (int b = b1; b <= b2; ++b) {
    const double n = h->GetBinContent(b), m = f->Eval(h->GetBinCenter(b));
    if (m <= 0) continue;
    r.chi2 += 2 * (m - n + (n > 0 ? n * std::log(n / m) : 0));
    ++nb;
  }
  r.ndf = nb - 5;
  if (keep) *keep = f; else delete f;
  return r;
}

// Fill h with the named column of a comma-separated file with a header line.
bool FillFromCsv(TH1* h, const char* csvName, const char* column)
{
  std::ifstream in(csvName);
  if (!in) { std::cerr << "Cannot open " << csvName << "\n"; return false; }

  std::string line, field;
  std::getline(in, line);
  if (!line.empty() && line.back() == '\r') line.pop_back();
  std::vector<std::string> names;
  std::istringstream hs(line);
  while (std::getline(hs, field, ',')) names.push_back(field);
  const auto it = std::find(names.begin(), names.end(), std::string(column));
  if (it == names.end()) {
    std::cerr << "Column '" << column << "' not found. Available columns:";
    for (const auto& n : names) std::cerr << " " << n;
    std::cerr << "\n";
    return false;
  }
  const int col = static_cast<int>(it - names.begin());

  long filled = 0, skipped = 0;
  while (std::getline(in, line)) {
    if (!line.empty() && line.back() == '\r') line.pop_back();
    if (line.empty()) { ++skipped; continue; }
    std::istringstream ss(line);
    int i = 0;
    bool ok = false;
    while (std::getline(ss, field, ',')) {
      if (i == col) { ok = !field.empty(); break; }
      ++i;
    }
    if (!ok) { ++skipped; continue; }
    try { h->Fill(std::stod(field)); ++filled; }
    catch (...) { ++skipped; }
  }
  printf("Read %s: column %d '%s', filled %ld, skipped %ld\n", csvName, col + 1, column, filled, skipped);
  return filled > 0;
}

}  // namespace pp

void fit_photopeak(const char* csvName = "A01_TrigOnSum_VoffAdjusting_Normal_Cs137.csv",
                   const char* column  = "Siphra_sum")
{
  using namespace pp;
  const char* histName = column;  // used in titles and printout

  // ---- Fill the histogram straight from the CSV (owned by gROOT, so it stays available at the prompt) ----
  gROOT->cd();
  delete gROOT->Get("h_pp_data");
  TH1D* h = new TH1D("h_pp_data", Form("%s;%s [ADC];Counts / ADC", column, column), 4096, -0.5, 4095.5);
  h->SetDirectory(gROOT);
  if (!FillFromCsv(h, csvName, column)) return;

  // ---- Starting values from the histogram itself ----
  TH1D* hs = static_cast<TH1D*>(h->Rebin(4, "h_pp_smooth"));  // light smoothing for the half-max walk
  hs->SetDirectory(nullptr);
  hs->GetXaxis()->SetRangeUser(200, 4000);                     // skip low-ADC noise and the 4095 bin
  const int bmax = hs->GetMaximumBin();
  const double mu0 = hs->GetBinCenter(bmax), hmax = hs->GetBinContent(bmax);
  int bl = bmax, br = bmax;
  while (bl > 1 && hs->GetBinContent(bl) > hmax / 2) --bl;
  while (br < hs->GetNbinsX() && hs->GetBinContent(br) > hmax / 2) ++br;
  const double fwhm0 = hs->GetBinCenter(br) - hs->GetBinCenter(bl);
  const double sig0 = fwhm0 / kFWHM;
  delete hs;

  const double B0 = MeanContent(h, mu0 + 4 * sig0, mu0 + 7 * sig0);
  const double S0 = std::max(MeanContent(h, mu0 - 5 * sig0, mu0 - 3 * sig0) - B0, 0.0);
  const double A0 = std::max(hmax / 4.0 - B0 - 0.5 * S0, 1.0);  // hmax was per 4 ADC
  printf("Start values: mu0=%.1f  FWHM0=%.1f  sigma0=%.1f  A0=%.1f  S0=%.1f  B0=%.2f (per ADC)\n",
         mu0, fwhm0, sig0, A0, S0, B0);

  // Gaussian-only pre-fit over mu0 +- 1 sigma0 to refine mu and sigma
  TF1 g("f_pp_pre", "gaus", mu0 - sig0, mu0 + sig0);
  g.SetParameters(A0, mu0, sig0);
  h->Fit(&g, "LRQN0");
  std::vector<double> p0 = {g.GetParameter(0), g.GetParameter(1), std::abs(g.GetParameter(2)), S0, B0};

  // ---- Main fit: [mu-3s, mu+4s], range recomputed once from the first fit ----
  Result r = DoFit(h, p0[1] - 3 * p0[2], p0[1] + 4 * p0[2], p0);
  if (r.status != 0) { std::cerr << "First fit failed, status " << r.status << "\n"; return; }
  TF1* fbest = nullptr;
  const double lo = r.mu - 3 * r.sigma, hi = r.mu + 4 * r.sigma;
  r = DoFit(h, lo, hi, r.par, &fbest);
  if (r.status != 0) { std::cerr << "Main fit failed, status " << r.status << "\n"; return; }
  fbest->SetName("f_photopeak");
  fbest->SetTitle("Photopeak fit: gaus + erfc step + const");

  // ---- Systematics: range variations and 4-ADC rebinning ----
  printf("\nSystematic variations (R = FWHM/mu):\n");
  printf("  %-26s %8s %8s %8s  %s\n", "variation", "mu", "FWHM", "R [%]", "status");
  std::vector<double> Rs;
  auto report = [&](const char* name, const Result& v) {
    printf("  %-26s %8.2f %8.2f %8.3f  %d\n", name, v.mu, kFWHM * v.sigma, 100 * v.R, v.status);
    if (v.status == 0) Rs.push_back(v.R);
  };
  for (double kl : {2.5, 3.5})
    for (double kh : {3.0, 5.0}) {
      Result v = DoFit(h, r.mu - kl * r.sigma, r.mu + kh * r.sigma, r.par);
      report(Form("range [-%.1fs, +%.1fs]", kl, kh), v);
    }
  {
    TH1D* h4 = static_cast<TH1D*>(h->Rebin(4, "h_pp_rebin4"));
    h4->SetDirectory(nullptr);
    report("rebin 4, nominal range", DoFit(h4, lo, hi, r.par));
    delete h4;
  }
  double sysR = 0;
  for (double x : Rs) sysR = std::max(sysR, std::abs(x - r.R));

  // ---- Print the result ----
  const double fwhm = kFWHM * r.sigma, efwhm = kFWHM * r.esigma;
  printf("\n=== Photopeak fit (%s, range %.1f-%.1f ADC, binned Poisson likelihood) ===\n", histName, lo, hi);
  printf("  status       %d\n", r.status);
  printf("  centroid mu  %.2f +- %.2f ADC\n", r.mu, r.emu);
  printf("  sigma        %.2f +- %.2f ADC\n", r.sigma, r.esigma);
  printf("  FWHM         %.2f +- %.2f ADC\n", fwhm, efwhm);
  printf("  step S       %.2f counts/ADC,  flat B  %.3f counts/ADC\n", r.par[3], r.par[4]);
  printf("  chi2/ndf     %.1f / %d = %.3f  (Baker-Cousins)\n", r.chi2, r.ndf, r.chi2 / r.ndf);
  printf("  RESOLUTION   R = FWHM/mu = %.2f %% +- %.2f %% (stat) +- %.2f %% (sys, max deviation)\n",
         100 * r.R, 100 * r.eR, 100 * sysR);
  printf("  Note: assumes ADC 0 = 0 keV (no pedestal offset in Siphra_sum).\n");

  // ---- Draw: fit with components on top, pulls (4-ADC bins) below ----
  gStyle->SetOptStat(0);

  // Separate copy for the full-range canvas, made before the zoomed view changes h's axis range/labels.
  gROOT->cd();
  delete gROOT->Get("h_pp_full");
  TH1D* hfull = static_cast<TH1D*>(h->Clone("h_pp_full"));
  hfull->SetDirectory(gROOT);
  hfull->SetStats(false);  // per-histogram, so it also holds when the canvas is reopened from the file
  delete gROOT->GetListOfCanvases()->FindObject("c_photopeak_fit");
  TCanvas* c = new TCanvas("c_photopeak_fit", "Photopeak fit", 1000, 750);
  TPad* top = new TPad("p_top", "", 0, 0.3, 1, 1);
  TPad* bot = new TPad("p_bot", "", 0, 0, 1, 0.3);
  top->SetBottomMargin(0.02); bot->SetTopMargin(0.02); bot->SetBottomMargin(0.3);
  top->Draw(); bot->Draw();

  top->cd();
  const double xmin = std::max(0.0, r.mu - 7 * r.sigma), xmax = r.mu + 8 * r.sigma;
  h->GetXaxis()->SetRangeUser(xmin, xmax);
  h->SetLineColor(kGray + 2);
  h->SetStats(false);
  h->SetTitle(Form("%s photopeak fit;;Counts / ADC", histName));
  h->GetXaxis()->SetLabelSize(0);
  h->Draw("hist");
  fbest->SetLineColor(kRed + 1); fbest->SetLineWidth(3);
  fbest->Draw("same");

  for (const char* n : {"f_pp_gaus", "f_pp_step", "f_pp_const"}) delete gROOT->GetListOfFunctions()->FindObject(n);
  TF1* fg = new TF1("f_pp_gaus", kGausExpr, lo, hi);
  TF1* fsb = new TF1("f_pp_step", kStepExpr, lo, hi);
  for (TF1* fc : {fg, fsb}) { fc->SetParameters(fbest->GetParameters()); fc->SetNpx(1000); fc->SetLineWidth(2); fc->SetLineStyle(2); }
  fg->SetLineColor(kBlue + 1); fsb->SetLineColor(kGreen + 2);
  TF1* fB = new TF1("f_pp_const", "[0]", lo, hi); fB->SetParameter(0, r.par[4]);
  fB->SetLineColor(kMagenta + 1); fB->SetLineStyle(3); fB->SetLineWidth(2);
  fg->Draw("same"); fsb->Draw("same"); fB->Draw("same");

  TLegend* leg = new TLegend(0.62, 0.62, 0.89, 0.88);
  leg->AddEntry(h, "data", "l");
  leg->AddEntry(fbest, "total fit", "l");
  leg->AddEntry(fg, "Gaussian (photopeak)", "l");
  leg->AddEntry(fsb, "step + const", "l");
  leg->AddEntry(fB, "const", "l");
  leg->Draw();

  TPaveText* pt = new TPaveText(0.12, 0.62, 0.40, 0.88, "NDC");
  pt->SetFillColor(0); pt->SetTextAlign(12);
  pt->AddText(Form("#mu = %.1f #pm %.1f ADC", r.mu, r.emu));
  pt->AddText(Form("FWHM = %.1f #pm %.1f ADC", fwhm, efwhm));
  pt->AddText(Form("R = %.2f #pm %.2f (stat) #pm %.2f (sys) %%", 100 * r.R, 100 * r.eR, 100 * sysR));
  pt->AddText(Form("#chi^{2}_{BC}/ndf = %.0f/%d", r.chi2, r.ndf));
  pt->Draw();

  bot->cd();
  TGraphErrors* gp = new TGraphErrors();
  gp->SetName("g_pp_pulls");
  for (int b = h->FindBin(xmin); b + 3 <= h->FindBin(xmax); b += 4) {
    double n = 0;
    for (int k = 0; k < 4; ++k) n += h->GetBinContent(b + k);
    const double x1 = h->GetBinLowEdge(b), x2 = h->GetBinLowEdge(b + 4);
    if (x1 < lo || x2 > hi) continue;
    const double m = fbest->Integral(x1, x2);  // f is per 1 ADC
    if (m <= 0) continue;
    const int i = gp->GetN();
    gp->SetPoint(i, 0.5 * (x1 + x2), (n - m) / std::sqrt(m));
    gp->SetPointError(i, 0, 1);
  }
  gp->SetTitle(Form(";%s [ADC];pull (4-ADC bins)", histName));
  gp->SetMarkerStyle(20); gp->SetMarkerSize(0.5);
  gp->Draw("AP");
  gp->GetXaxis()->SetLimits(xmin, xmax);
  gp->GetYaxis()->SetRangeUser(-5, 5);
  for (TAxis* ax : {gp->GetXaxis(), gp->GetYaxis()}) { ax->SetLabelSize(0.10); ax->SetTitleSize(0.11); }
  gp->GetYaxis()->SetTitleOffset(0.4); gp->GetYaxis()->SetNdivisions(505);
  TLine* l0 = new TLine(xmin, 0, xmax, 0); l0->SetLineStyle(2); l0->Draw();
  c->cd();
  c->Update();

  // ---- Full-range canvas: whole spectrum, linear axes, same fit + components ----
  delete gROOT->GetListOfCanvases()->FindObject("c_full_spectrum");
  TCanvas* cf = new TCanvas("c_full_spectrum", "Full spectrum with photopeak fit", 60, 60, 900, 600);
  cf->cd();
  hfull->SetTitle(Form("%s full spectrum with photopeak fit;%s [ADC];Counts / ADC", histName, histName));
  hfull->SetLineColor(kGray + 2);
  hfull->Draw("hist");
  fbest->Draw("same");
  fg->Draw("same"); fsb->Draw("same"); fB->Draw("same");

  TLegend* legf = new TLegend(0.62, 0.62, 0.89, 0.88);
  legf->AddEntry(hfull, "data", "l");
  legf->AddEntry(fbest, Form("total fit (%.0f-%.0f ADC)", lo, hi), "l");
  legf->AddEntry(fg, "Gaussian (photopeak)", "l");
  legf->AddEntry(fsb, "step + const", "l");
  legf->AddEntry(fB, "const", "l");
  legf->Draw();

  TPaveText* ptf = new TPaveText(0.62, 0.42, 0.89, 0.60, "NDC");
  ptf->SetFillColor(0); ptf->SetTextAlign(12);
  ptf->AddText(Form("#mu = %.1f #pm %.1f ADC", r.mu, r.emu));
  ptf->AddText(Form("FWHM = %.1f #pm %.1f ADC", fwhm, efwhm));
  ptf->AddText(Form("R = %.2f #pm %.2f (stat) #pm %.2f (sys) %%", 100 * r.R, 100 * r.eR, 100 * sysR));
  ptf->Draw();
  cf->Update();
  // Nothing is written to disk; save canvases yourself when happy, e.g. c_full_spectrum->SaveAs("full.png").
}
