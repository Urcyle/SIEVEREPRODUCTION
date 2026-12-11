"""Strict hardware-event records for one cache replay and matched no-op subtraction."""
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import resource
import subprocess
import tempfile
import time

from .baseline_run import process_tree_rss, stop_process
from .run import GIB, _atomic_record, check_memory, file_sha256, mem_available_bytes, parse_sim_output, run_id

COMMIT='0861f8261c37b8286a70449a1defb5a4749c72d2'
REGION='single-cache-replay-loop-v1'
SCOPE='current-thread:user-only;kernel/hypervisor-excluded'
POLICIES={'nop':'nop','fifo':'FIFO','lru':'LRU','sieve':'Sieve'}
EFFECTIVE_ENV={'PATH':os.defpath,'LANG':'C','LC_ALL':'C','TZ':'UTC',
               'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','SIEVE_PERF_INSTRUCTIONS':'1'}


def effective_environment(measure):
    return {k:v for k,v in EFFECTIVE_ENV.items() if measure or k!='SIEVE_PERF_INSTRUCTIONS'}


def child_setup(cpu, address_limit):
    os.sched_setaffinity(0,{cpu})
    resource.setrlimit(resource.RLIMIT_AS,(address_limit,address_limit))


def machine_context(cpu):
    paths={'governor':f'/sys/devices/system/cpu/cpu{cpu}/cpufreq/scaling_governor',
           'current_frequency_khz':f'/sys/devices/system/cpu/cpu{cpu}/cpufreq/scaling_cur_freq',
           'core_id':f'/sys/devices/system/cpu/cpu{cpu}/topology/core_id',
           'smt_siblings':f'/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings_list',
           'boost':'/sys/devices/system/cpu/cpufreq/boost','aslr':'/proc/sys/kernel/randomize_va_space'}
    result={'load_average':list(os.getloadavg())}
    for key,path in paths.items():
        try:result[key]=Path(path).read_text().strip()
        except OSError:result[key]=None
    result['power_supplies']={}
    for path in Path('/sys/class/power_supply').glob('*'):
        values={}
        for field in ('type','online','status'):
            try:values[field]=(path/field).read_text().strip()
            except OSError:pass
        if values:result['power_supplies'][path.name]=values
    return result


def command_for(spec):
    return [spec['binary_path'],spec['trace_path'],'oracleGeneral',spec['policy'],str(spec['capacity_objects']),
            '--ignore-obj-size','1','--num-thread','1','--warmup-sec','-1']


def unique_json(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError('duplicate instruction JSON field')
        result[key]=value
    return result


def parse_instructions(output, *, n_req, cpu):
    lines=[line for line in output.splitlines() if line.startswith('SIEVE_INSTRUCTIONS')]
    if len(lines)!=1 or not lines[0].startswith('SIEVE_INSTRUCTIONS '):
        raise ValueError('missing, duplicated or malformed hardware instruction record')
    record=json.loads(lines[0][len('SIEVE_INSTRUCTIONS '):],object_pairs_hook=unique_json)
    integers=('instructions','n_req','time_enabled_ns','time_running_ns','cpu_start','cpu_end')
    if (set(record)!=set(integers)|{'event','scope','region','source_commit'} or
            any(type(record[k]) is not int or not 0<=record[k]<2**64 for k in integers) or record['instructions']<=0 or
            record['n_req']<=0 or record['n_req']!=n_req or record['time_enabled_ns']<=0 or
            record['time_enabled_ns']!=record['time_running_ns'] or
            record['cpu_start']!=cpu or record['cpu_end']!=cpu or
            record['event']!='hardware-instructions' or record['scope']!=SCOPE or
            record['region']!=REGION or record['source_commit']!=COMMIT):
        raise ValueError('hardware count/scope/region/time/CPU/source differs from protocol')
    return record


def paired_difference(policy, noop):
    if (policy['spec']['policy'] not in {'fifo','lru','sieve'} or noop['spec']['policy']!='nop' or
            policy['n_req']<=0 or policy['n_req']!=noop['n_req'] or
            {k:v for k,v in policy['spec'].items() if k!='policy'}!=
            {k:v for k,v in noop['spec'].items() if k!='policy'}):
        raise ValueError('policy/no-op pair does not share trace/capacity/repetition/protocol')
    difference=policy['instruction_event']['instructions']-noop['instruction_event']['instructions']
    return difference,difference/policy['n_req']


def validate_instruction_record(record, spec):
    if record.get('status')!='complete' or record.get('exit_code')!=0 or record.get('spec')!=spec:
        raise ValueError('stale or unsuccessful instruction completion')
    measure=spec.get('measure_instructions',True)
    if (record.get('command')!=command_for(spec) or record.get('environment')!=effective_environment(measure) or
            record.get('child_cpu_affinity')!=[spec['cpu']]):
        raise ValueError('saved command/environment/affinity differs from instruction protocol')
    if 'address_space_limit_bytes' in spec and record.get('child_address_space_limit_bytes')!=spec['address_space_limit_bytes']:
        raise ValueError('saved child address-space limit differs from configuration')
    path=Path(record['log'])
    if file_sha256(path)!=record['log_sha256']:raise ValueError('instruction raw log changed')
    output=path.read_text()
    exact=parse_sim_output(output,POLICIES[spec['policy']],None,spec['capacity_objects'],spec['unique_objects'])
    if any(record.get(k)!=v for k,v in exact.items()):raise ValueError('instruction counters differ from raw log')
    if record['n_req']!=spec['expected_requests']:raise ValueError('measured request count differs from input')
    if record['n_req_byte']!=record['n_req'] or record['n_miss_byte']!=record['n_miss']:
        raise ValueError('instruction counters are not object-unit byte counters')
    if measure:
        event=parse_instructions(output,n_req=record['n_req'],cpu=spec['cpu'])
        if event!=record['instruction_event']:raise ValueError('hardware counters differ from raw log')
    elif record['instruction_event'] is not None or 'SIEVE_INSTRUCTIONS' in output:
        raise ValueError('counter reference must not contain a hardware event')
    if spec['policy']=='nop' and record['n_miss']!=record['n_req']:raise ValueError('no-op must miss on all requests')
    if (any(type(record[k]) is not int for k in ('available_before_bytes','estimated_peak_bytes','peak_rss_kib')) or
            not 0<record['estimated_peak_bytes']<=12*GIB or record['peak_rss_kib']<0 or
            record['available_before_bytes']-record['estimated_peak_bytes']<4*GIB or
            record['peak_rss_kib']*1024>record['estimated_peak_bytes']):raise ValueError('instruction resource gate violated')


def run_instructions(*, trace, metadata, policy, capacity, fraction, repetition, cpu,
                     binary, output_root, manifest_hash, expected_counters=None,
                     measure_instructions=True, reference_id=None):
    if policy not in POLICIES or type(repetition) is not int or repetition<1 or capacity<=0:
        raise ValueError('unsupported instruction configuration')
    if cpu not in os.sched_getaffinity(0):raise ValueError('selected CPU is not allowed')
    trace,binary,output_root=Path(trace).resolve(),Path(binary).resolve(),Path(output_root)
    if file_sha256(trace)!=metadata['sha256']:raise ValueError('instruction input changed')
    root=Path(__file__).resolve().parents[1]
    inherited_hard=resource.getrlimit(resource.RLIMIT_AS)[1]
    address_limit=16*GIB if inherited_hard==resource.RLIM_INFINITY else min(16*GIB,inherited_hard)
    spec={'family':'matched-instructions-v1' if measure_instructions else 'instruction-count-reference-v1','artifact_commit':COMMIT,
          'trace_label':metadata['label'],'trace_sha256':metadata['sha256'],
          'trace_raw_sha256':metadata.get('raw_sha256',metadata['sha256']),
          'workload_parameters':metadata['parameters'],
          'trace_path':str(trace),'binary_path':str(binary),
          'binary_sha256':file_sha256(binary),'patch_sha256':file_sha256(root/('patches/instructions.patch' if measure_instructions else 'patches/exact-counters.patch')),
          'runner_sha256':file_sha256(Path(__file__)),'configuration_manifest_sha256':manifest_hash,
          'policy':policy,'capacity_objects':capacity,'capacity_fraction':fraction,
          'unique_objects':metadata['unique_objects'],'expected_requests':metadata['record_count'],
          'ignore_object_size':True,'warmup_seconds':-1,'threads':1,
          'repetition':repetition,'cpu':cpu,'region':REGION,'event_scope':SCOPE,
          'measure_instructions':measure_instructions,'address_space_limit_bytes':address_limit}
    identity=run_id(spec);folder=output_root/'runs'/identity;folder.mkdir(parents=True,exist_ok=True)
    with (output_root/'.simulation.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        complete=folder/'complete.json'
        if complete.exists():
            record=json.loads(complete.read_text());validate_instruction_record(record,spec)
            if record.get('reference_run_id')!=reference_id:raise ValueError('cached production reference differs')
            if expected_counters and any(record[k]!=v for k,v in expected_counters.items()):
                raise ValueError('cached instruction decisions differ from production reference')
            return record
        available=mem_available_bytes();check_memory(available,GIB)
        attempt=1
        while (folder/f'attempt-{attempt:04d}.json').exists():attempt+=1
        prefix=folder/f'attempt-{attempt:04d}';log=prefix.with_suffix('.log')
        command=command_for(spec)
        environment=effective_environment(measure_instructions)
        record={'run_id':identity,'spec':spec,'command':command,'environment':environment,
                'child_cpu_affinity':[cpu],'attempt':attempt,'status':'running','log':str(log),
                'available_before_bytes':available,'estimated_peak_bytes':GIB,
                'started_at_utc':datetime.now(timezone.utc).isoformat(),
                'machine_context_before':machine_context(cpu),
                'child_address_space_limit_bytes':address_limit,'reference_run_id':reference_id,
                'resource_measurement_method':'Linux os.wait4 ru_maxrss; live proc-tree RSS every0.25s'}
        _atomic_record(prefix.with_suffix('.json'),record)
        process=None;start=time.monotonic()
        try:
            with log.open('w') as output,tempfile.TemporaryDirectory(prefix='instruction-replay-',dir=output_root) as scratch:
                record['available_before_bytes']=mem_available_bytes();check_memory(record['available_before_bytes'],GIB)
                process=subprocess.Popen(command,cwd=scratch,stdout=output,stderr=subprocess.STDOUT,
                    env=environment,start_new_session=True,preexec_fn=lambda:child_setup(cpu,address_limit))
                try:
                    if os.sched_getaffinity(process.pid)!={cpu}:raise ValueError('child affinity differs from protocol')
                except ProcessLookupError:
                    # The completed event still verifies both endpoint CPUs.
                    pass
                live_peak=0
                while True:
                    pid,status,usage=os.wait4(process.pid,os.WNOHANG)
                    if pid:
                        process.returncode=os.waitstatus_to_exitcode(status)
                        record.update(exit_code=process.returncode,peak_rss_kib=usage.ru_maxrss)
                        break
                    live_peak=max(live_peak,process_tree_rss(process.pid))
                    if live_peak>12*GIB or mem_available_bytes()<4*GIB:
                        raise MemoryError('live instruction RSS/headroom gate failed')
                    time.sleep(.25)
                record['sampled_process_tree_peak_bytes']=live_peak
            record.update(elapsed_seconds=time.monotonic()-start,log_sha256=file_sha256(log),
                          finished_at_utc=datetime.now(timezone.utc).isoformat(),machine_context_after=machine_context(cpu))
            if record['exit_code']!=0:raise RuntimeError(f"instruction simulator exited {record['exit_code']}")
            output=log.read_text();exact=parse_sim_output(output,POLICIES[policy],None,capacity,metadata['unique_objects'])
            record.update(exact,instruction_event=parse_instructions(output,n_req=exact['n_req'],cpu=cpu)
                          if measure_instructions else None,status='complete')
            validate_instruction_record(record,spec)
            if expected_counters and any(record[k]!=v for k,v in expected_counters.items()):
                raise ValueError('instruction decisions differ from production reference')
            _atomic_record(prefix.with_suffix('.json'),record);_atomic_record(complete,record)
            return record
        except BaseException as error:
            stop_process(process)
            record.update(status='failed',error=f'{type(error).__name__}: {error}',
                          elapsed_seconds=time.monotonic()-start,finished_at_utc=datetime.now(timezone.utc).isoformat())
            if process is not None:record['exit_code']=process.returncode
            if log.exists():record['log_sha256']=file_sha256(log)
            _atomic_record(prefix.with_suffix('.json'),record)
            raise
