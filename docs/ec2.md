# EC2 runbook

Reference configuration: one On-Demand c6g.2xlarge in us-west-2, Canonical Ubuntu Server 24.04 LTS ARM64, default CPU configuration and an 8 GiB gp3 root disk. In AWS CloudShell resolve the regional AMI:

~~~bash
REGION=us-west-2
AMI=$(aws ssm get-parameter --region "$REGION" --name /aws/service/canonical/ubuntu/server/24.04/stable/current/arm64/hvm/ebs-gp3/ami-id --query Parameter.Value --output text)
aws ec2 describe-images --region "$REGION" --owners 099720109477 --image-ids "$AMI" --query 'Images[0].[ImageId,Name,Architecture,CreationDate]' --output table
~~~

Launch the returned AMI with your SSH key and SSH access from your address. Connect as ubuntu. Save the literal AMI ID, instance type, and region alongside your results.

~~~bash
sudo apt-get update && sudo apt-get install -y git g++ python3
git clone https://github.com/manishklach/quorum-cpu.git
cd quorum-cpu
{
  git rev-parse HEAD
  uname -a
  lscpu -e=CPU,CORE,SOCKET,ONLINE
  grep Cpus_allowed_list /proc/self/status
  g++ --version
  python3 --version
} | tee host.txt
~~~

Expect eight logical CPUs on separate cores. The first four allowed CPUs run workers; the last allowed CPU runs coordination and arrivals. Verify that the selected CPUs have distinct core/socket pairs. Check the running kernel for future sched_ext work:

~~~bash
grep SCHED_CLASS_EXT "/boot/config-$(uname -r)"
cat /sys/kernel/sched_ext/state 2>/dev/null || true
~~~

A missing config file leaves support unknown. CONFIG_SCHED_CLASS_EXT=y means compiled in. A disabled runtime state is appropriate for a stock-scheduler baseline. The benchmark requires no BPF and runs with an ordinary user account. A stock scx scheduler load/run/unload is a future gate before writing custom BPF.

~~~bash
set -o pipefail
python3 -u run.py --cal-seconds 15 --seconds 30 --seeds 10 --out baseline.csv | tee baseline.log
~~~

Copy baseline.csv, baseline.log and host.txt off the host and terminate the instance when finished. The runner refuses to overwrite an existing CSV.
