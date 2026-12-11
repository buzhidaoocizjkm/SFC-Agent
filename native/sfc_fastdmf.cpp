// C ABI around the original, unmodified Pedro Mediano FastDMF core.
// See vendor/fastdmf/LICENSE (BSD-3-Clause) and Eigen's own notices.
#include <chrono>
#include <vector>
#include <stdexcept>
#include <new>
#include <cstring>
#include <cmath>
#include "vendor/fastdmf/DMF.hpp"
#ifdef _WIN32
#define SFC_EXPORT extern "C" __declspec(dllexport)
#else
#define SFC_EXPORT extern "C"
#endif

SFC_EXPORT int sfc_fastdmf(const double* c, size_t n, size_t steps,
                         double tr, double g, unsigned int seed, size_t batch,
                         double* output, size_t output_count, char* error, size_t error_count) {
 try {
  if (!c || !output || n<2 || tr<=0 || batch<1 || steps%batch) throw std::invalid_argument("Invalid dimensions or batching");
  size_t frames=static_cast<size_t>(steps*.001/tr);
  if (frames<1 || output_count<n*frames) throw std::invalid_argument("Output buffer too small");
  std::map<std::string,std::vector<double>> storage;
  auto scalar=[&](std::string name,double value){storage[name]={value};};
  scalar("receptors",0);scalar("dt",.1);scalar("taon",100);scalar("taog",10);
  scalar("gamma",.641);scalar("sigma",.01);scalar("JN",.15);scalar("I0",.382);
  scalar("Jexte",1);scalar("Jexti",.7);scalar("w",1.4);scalar("de",.16);
  scalar("Ie",125./310.);scalar("g_e",310);scalar("di",.087);scalar("Ii",177./615.);
  scalar("g_i",615);scalar("wgaine",0);scalar("wgaini",0);scalar("G",g);
  scalar("TR",tr);scalar("dtt",.001);scalar("batch_size",batch);scalar("seed",seed);
  storage["C"]=std::vector<double>(c,c+n*n);storage["J"]=std::vector<double>(n,1.);
  for(size_t j=0;j<n;j++)for(size_t i=0;i<n;i++) storage["J"][j]+=.75*g*c[i+n*j];
  ParamStruct params;
  for(auto& item:storage) {
   params[item.first]=item.second.data();
   params["isvector_"+item.first]=item.second.size()>1?item.second.data():nullptr;
  }
  checkParams(params);
  // Original integrator starts its sampling counter at one. Spare capacity
  // protects its final boundary write; only its declared floor(frames) is returned.
  std::vector<double> rates(n*2*batch,0.),bold(n*(frames+2),0.);
  DMFSimulator simulator(params,steps,n,false,true);
  simulator.run(rates.data(),bold.data());
  for(size_t i=0;i<n*frames;i++)if(!std::isfinite(bold[i]))throw std::runtime_error("Nonfinite BOLD");
  std::memcpy(output,bold.data(),n*frames*sizeof(double));
  return 0;
 } catch(const std::exception& exc) {
  if(error && error_count) {std::strncpy(error,exc.what(),error_count-1);error[error_count-1]=0;}
  return 1;
 }
}
