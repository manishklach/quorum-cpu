#define _GNU_SOURCE 1
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <random>
#include <stdexcept>
#include <thread>
#include <vector>
#include <unistd.h>
#include <sched.h>
#include <signal.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/wait.h>
#include <sys/syscall.h>
#include <linux/futex.h>
#include <climits>
#include <cerrno>
using Clock=std::chrono::steady_clock;
double now(){return std::chrono::duration<double>(Clock::now().time_since_epoch()).count();}
constexpr int slots=16;
struct alignas(64) Slot {
    std::atomic<int> permit{0}, version{0}, done{0};
    int units=0;
};
static_assert(std::atomic<int>::is_always_lock_free && sizeof(std::atomic<int>)==4);
void wake(Slot& s){syscall(SYS_futex,&s.permit,FUTEX_WAKE,1,nullptr,nullptr,0);}
void worker(Slot& s){
    int current=0,left=0;
    volatile uint64_t hash=1;
    for(;;){
        if(!s.permit.load()){syscall(SYS_futex,&s.permit,FUTEX_WAIT,0,nullptr,nullptr,0);continue;}
        int v=s.version.load();
        if(v!=current){current=v;left=s.units;}
        if(s.permit.load()==2){s.done.store(v);continue;} // cancellation acknowledgement
        if(s.done.load()==v){std::this_thread::yield();continue;}
        for(int i=0;i<16000;i++) hash=hash*6364136223846793005ULL+1;
        if(--left==0)s.done.store(v);
    }
}
struct Job {double deadline; int svc,id,accepted=0,next=0;int units[8];};
int main(int argc,char** argv){
    if(argc!=4){fprintf(stderr,"usage: bench requests_per_second seconds seed\n");return 2;}
    double rate=atof(argv[1]),duration=atof(argv[2]);
    if(!(rate>0 && duration>0))return 2;
    cpu_set_t set; sched_getaffinity(0,sizeof(set),&set);
    std::vector<int> cpus;
    for(int i=0;i<CPU_SETSIZE;i++)if(CPU_ISSET(i,&set))cpus.push_back(i);
    if(cpus.size()<3){fprintf(stderr,"Need at least 3 allowed CPUs\n");return 2;}
    int cores=std::min(4,(int)cpus.size()-1);
    auto pool=new(mmap(nullptr,sizeof(Slot)*slots,PROT_READ|PROT_WRITE,MAP_SHARED|MAP_ANONYMOUS,-1,0)) Slot[slots];
    pid_t parent=getpid(),children[2];
    for(int svc=0;svc<2;svc++){
        children[svc]=fork();
        if(children[svc]<0)return 2;
        if(children[svc]==0){
            prctl(PR_SET_PDEATHSIG,SIGTERM);if(getppid()!=parent)_exit(1);
            CPU_ZERO(&set);for(int i=0;i<cores;i++)CPU_SET(cpus[i],&set);
            if(sched_setaffinity(0,sizeof(set),&set))_exit(2);
            std::vector<std::thread> threads;
            for(int i=svc*8;i<svc*8+8;i++)threads.emplace_back(worker,std::ref(pool[i]));
            for(auto& t:threads)t.join();
            _exit(0);
        }
    }
    CPU_ZERO(&set);CPU_SET(cpus.back(),&set);if(sched_setaffinity(0,sizeof(set),&set))return 2;
    std::mt19937 rng(atoi(argv[3]));
    std::exponential_distribution<double> gap(rate);
    int delayed[2]{}, offered[2]{},good[2]{},rejected[2]{},late[2]{},owners[slots]{},serial=0;
    std::map<int,Job> jobs;
    double start=now()+0.05,arrival=start+gap(rng),maxLag=0;
    while(arrival<start+duration || !jobs.empty()){
        double t=now();
        while(arrival<start+duration && arrival<=t){
            int hot=int((arrival-start)*4)%2,svc=(rng()%5)?hot:1-hot;
            Job j{arrival+.100,svc,++serial};
            for(int& n:j.units)n=(rng()%10==0)?600:60;
            const double arrivalLag = now() - arrival;
            offered[svc]++;
            if (arrivalLag >= 0.050) delayed[svc]++;
            maxLag = std::max(maxLag, arrivalLag);
            if(jobs.size()>=size_t(cores*4))rejected[svc]++;
            else jobs.emplace(j.id,j);
            arrival+=gap(rng);
        }
        for(int i=0;i<slots;i++)if(owners[i] && pool[i].done.load()==pool[i].version.load()){
            auto it=jobs.find(owners[i]);if(it!=jobs.end())it->second.accepted++;
            owners[i]=0;pool[i].permit.store(0);
        }
        for(auto it=jobs.begin();it!=jobs.end();){
            auto& j=it->second;
            if(t>=j.deadline || j.accepted>=5){
                if(t<j.deadline)good[j.svc]++;else late[j.svc]++;
                it=jobs.erase(it);
            }else ++it;
        }
        int demand=0;for(auto& p:jobs)demand+=5-p.second.accepted;
        int budget=cores;
        bool selected[slots]{};
        for(auto& p:jobs){
            auto& j=p.second;
            int want=std::min(budget,5-j.accepted+int(demand<cores));
            for(int i=j.svc*8;i<j.svc*8+8 && want;i++)if(owners[i]==j.id){
                selected[i]=true;--want;--budget;
            }
            for(int i=j.svc*8;i<j.svc*8+8 && want && j.next<8;i++){
                // Reuse a slot only after its worker has acknowledged the old assignment.
                if(owners[i])continue;
                pool[i].units=j.units[j.next++];pool[i].version.fetch_add(1);
                owners[i]=j.id;selected[i]=true;--want;--budget;
            }
        }
        for(int i=0;i<slots;i++){
            if(owners[i] && !jobs.count(owners[i])){
                // Ask the worker to abandon remaining units at its next checkpoint.
                pool[i].permit.store(2);wake(pool[i]);continue;
            }
            int v=selected[i];if(pool[i].permit.exchange(v)!=v && v)wake(pool[i]);
        }
        std::this_thread::sleep_for(std::chrono::microseconds(50));
    }
    for(auto pid:children){kill(pid,SIGTERM);waitpid(pid,nullptr,0);}
    for(int s=0;s<2;s++)printf("%d,%d,%d,%d,%d,%.3f,%.3f,%d\n",s,offered[s],good[s],rejected[s],late[s],good[s]/duration,maxLag*1000,delayed[s]);
}

