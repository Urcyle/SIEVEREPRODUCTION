"""Plots for a declared common artifact policy set on selected public inputs."""
import csv
from hashlib import sha256
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .baseline_run import COMMIT, POLICIES, validate_record
from .core import reduction
from .run import POLICIES as ORIGINAL_OUTPUT, parse_sim_output, run_id

matplotlib.rcParams["svg.hashsalt"] = "sieve-seeded-public-baselines-v1"
LABELS = {"fifo":"FIFO", "lru":"LRU", "clock":"CLOCK", "arc":"ARC", "sieve":"SIEVE",
          "twoq":"TwoQ", "lirs":"LIRS", "tinylfu_snapshot":"W-TinyLFU snapshot",
          "blru":"B-LRU (artifact admission)", "hyperbolic":"Hyperbolic", "lhd":"LHD", "cacheus":"CACHEUS"}
ORDER = tuple(LABELS)
CANDIDATES = tuple(policy for policy in ORDER if policy != 'fifo')
INPUTS = ("meta_reag", "twitter_cluster26")
FRACTIONS = (0.001, 0.1)
STOCHASTIC = ("hyperbolic", "lhd", "cacheus")


def validate_original(record):
    spec=record['spec']
    if (record['status']!='complete' or record['exit_code']!=0 or spec['policy'] not in {'fifo','lru','clock','arc','sieve'} or
            spec.get('artifact_commit')!=COMMIT or spec.get('ignore_object_size') is not True or
            spec.get('warmup_seconds')!=-1 or spec.get('threads')!=1):
        raise ValueError('unsupported original public protocol/source')
    if record['policy']!=ORIGINAL_OUTPUT[spec['policy']]:
        raise ValueError('original raw policy differs from configured CLI mapping')
    exact=parse_sim_output(Path(record['log']).read_text(),ORIGINAL_OUTPUT[spec['policy']],spec['capacity_fraction'])
    if any(record[k]!=v for k,v in exact.items()):
        raise ValueError('original public counter/log mismatch')


def require_trace_across_capacities(records):
    for label in INPUTS:
        identities={(r['spec']['trace_sha256'],r['unique_objects'],r['n_req']) for key,r in records.items() if key[0]==label}
        if len(identities)!=1:
            raise ValueError('trace identity/footprint differs across capacities')


def require_identity(path, record):
    if record['run_id']!=run_id(record['spec']) or path.parent.name!=record['run_id']:
        raise ValueError('configuration hash differs from run ID/directory')


def require_seeded_protocol(record):
    spec=record['spec']
    if (spec.get('family')!='seeded-online-baselines' or spec['trace_label'] not in INPUTS or
            spec['capacity_fraction'] not in FRACTIONS or spec['policy_label'] not in POLICIES or
            spec['policy_configuration']!=POLICIES[spec['policy_label']] or
            spec.get('ignore_object_size') is not True or spec.get('warmup_seconds')!=-1 or spec.get('threads')!=1 or
            spec.get('artifact_commit')!=COMMIT):
        raise ValueError('seeded record differs from declared public study protocol')


def write_table(path, rows):
    with path.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def export(fig, root, name):
    paths=[]
    for ext in ("png","svg","pdf"):
        path=root/f"{name}.{ext}"
        metadata = {"Date":None} if ext=="svg" else {"CreationDate":None,"ModDate":None} if ext=="pdf" else {}
        fig.savefig(path,dpi=200,bbox_inches="tight",metadata=metadata)
        paths.append(path)
    plt.close(fig)
    return paths


def load_primary(parent):
    seeded=parent/"online_baselines_seeded"
    result={}
    original_policies={"fifo","lru","clock","arc","sieve"}
    for path in sorted((parent/"runs").glob("*/complete.json")):
        record=json.loads(path.read_text());spec=record['spec']
        key=(spec['workload_label'],spec['capacity_fraction'],spec['policy']) if 'capacity_fraction' in spec else None
        # Public studies may now include absolute-capacity and local policy-variant
        # records for the same trace; only select the original fractional protocol.
        if (key is None or key[0] not in INPUTS or key[1] not in FRACTIONS or
                key[2] not in original_policies or "capacity_objects" in spec or
                "eviction_params" in spec):
            continue
        require_identity(path,record)
        validate_original(record)
        if key in result: raise ValueError('duplicate original public configuration')
        result[key]=record
    additions=[]
    for path in sorted((seeded/"runs").glob("*/complete.json")):
        record=json.loads(path.read_text());spec=record['spec']
        require_identity(path,record)
        require_seeded_protocol(record)
        validate_record(record,spec)
        policy=spec['policy_label']
        if policy=='sieve_anchor':
            reference=result.get((spec['trace_label'],spec['capacity_fraction'],'sieve'))
            if (reference is None or any(record[k]!=reference[k] for k in ('cache_size','unique_objects','n_req','n_miss','n_req_byte','n_miss_byte')) or
                    any(spec[k]!=reference['spec'][k] for k in ('trace_sha256','artifact_commit','ignore_object_size','warmup_seconds','threads'))):
                raise ValueError('seeded SIEVE anchor differs from original baseline')
            continue
        if spec['rng_seed']!=42: continue
        if policy not in POLICIES or spec['policy_configuration']!=POLICIES[policy]:
            raise ValueError('additional policy defaults differ from declared study')
        key=(spec['trace_label'],spec['capacity_fraction'],policy)
        if key in result: raise ValueError('duplicate primary additional configuration')
        result[key]=record;additions.append(record)
    expected={(label,fraction,policy) for label in INPUTS for fraction in FRACTIONS for policy in ORDER}
    if set(result)!=expected: raise ValueError('common twelve-policy public set incomplete or unexpected')
    if len({(r['spec']['binary_sha256'],r['spec']['seed_patch_sha256'],r['spec']['runner_sha256'],
             r['spec']['configuration_manifest_sha256']) for r in additions})!=1:
        raise ValueError('additional comparisons mix build/configuration identities')
    if len({r['spec']['binary_sha256'] for key,r in result.items() if key[2] in original_policies})!=1:
        raise ValueError('original deterministic baselines mix binary identities')
    require_trace_across_capacities(result)
    for label in INPUTS:
        for fraction in FRACTIONS:
            records=[r for key,r in result.items() if key[:2]==(label,fraction)]
            identities={(r['spec']['trace_sha256'],r['unique_objects'],r['n_req'],r['cache_size'],
                         r['spec']['ignore_object_size'],r['spec']['warmup_seconds'],r['spec']['threads'],r['spec']['artifact_commit']) for r in records}
            if len(identities)!=1: raise ValueError('input/footprint/capacity/replay identities differ across policies')
    return result


def regenerate_primary(parent):
    root=parent/'online_baselines_seeded'
    records=load_primary(parent)
    rows=[];winners=[]
    for label in INPUTS:
        for fraction in FRACTIONS:
            fifo=records[(label,fraction,'fifo')]
            best=min(records[(label,fraction,p)]['n_miss'] for p in CANDIDATES)
            tied=[p for p in CANDIDATES if records[(label,fraction,p)]['n_miss']==best]
            for policy in ORDER:
                record=records[(label,fraction,policy)];spec=record['spec']
                rows.append({'trace':label,'capacity_fraction':fraction,'capacity_objects':record['cache_size'],
                             'unique_objects':record['unique_objects'],'policy':policy,'display_label':LABELS[policy],
                             'run_id':record['run_id'],'requests':record['n_req'],'misses':record['n_miss'],
                             'requested_bytes_counter':record['n_req_byte'],'missed_bytes_counter':record['n_miss_byte'],
                             'miss_ratio':record['n_miss']/record['n_req'],
                             'reduction_from_fifo':reduction(fifo['n_miss'],record['n_req'],record['n_miss']),
                             'trace_sha256':spec['trace_sha256'],'binary_sha256':spec['binary_sha256'],
                             'rng_seed':spec.get('rng_seed'),'source_family':spec.get('family','original-exact-counter-public'),
                             'elapsed_seconds':record['elapsed_seconds'],'peak_rss_kib':record['peak_rss_kib']})
            for policy in tied:
                winners.append({'trace':label,'capacity_fraction':fraction,'policy':policy,'misses':best,
                                'exact_tie_count':len(tied),'shared_credit':1/len(tied),'candidate_count':len(CANDIDATES),
                                'stochastic_rng_seed':42})
    table=root/'public_twelve_primary_seed42.csv';write_table(table,rows)
    winner_table=root/'public_twelve_primary_seed42_winners.csv';write_table(winner_table,winners)
    paths=[table,winner_table]
    for label in INPUTS:
        fig,axes=plt.subplots(2,2,figsize=(12,8),layout='constrained')
        for row_index,fraction in enumerate(FRACTIONS):
            selected=[r for r in rows if r['trace']==label and r['capacity_fraction']==fraction]
            for col,field in enumerate(('miss_ratio','reduction_from_fifo')):
                ax=axes[row_index,col]
                values=[r[field] for r in selected]
                ax.barh(range(len(selected)),values,color=['#278d41' if r['policy']=='sieve' else '#2676af' for r in selected])
                ax.set_yticks(range(len(selected)),[r['display_label'] for r in selected],fontsize=8)
                ax.invert_yaxis();ax.axvline(0,color='black',linewidth=.6);ax.grid(axis='x',alpha=.2)
                ax.set_xlabel('Object miss ratio' if col==0 else '(FIFO misses − policy misses) / max(FIFO, policy)')
                if col==0: ax.set_xlim(0,1)
                else: ax.set_xlim(min(0,min(values)-.01),max(.01,max(values)+.01))
                ax.set_title(f"{fraction*100:g}% footprint; C={selected[0]['capacity_objects']:,}",fontsize=10)
        fig.suptitle(f'Selected public {label}: twelve artifact policies, primary RNG seed 42')
        group_hash=sha256('\n'.join(sorted(r['run_id'] for r in rows if r['trace']==label)).encode()).hexdigest()[:12]
        fig.supxlabel(f"Complete {records[(label,.001,'fifo')]['n_req']:,}-request trace; cold start; sizes ignored; full paper corpus unverified.\n"
                      'Original deterministic build + controlled initialization/replay; W-TinyLFU snapshot retained.\n'
                      f'Comparison set {group_hash}; per-run configuration IDs and build hashes in source CSV.',fontsize=8)
        paths+=export(fig,root,f'{label}_twelve_primary_seed42')
    return paths


def regenerate_stochastic(parent):
    root=parent/'online_baselines_seeded'
    primary=load_primary(parent)
    records={}
    for path in sorted((root/'runs').glob('*/complete.json')):
        record=json.loads(path.read_text());spec=record['spec']
        if spec['policy_label'] not in STOCHASTIC: continue
        require_identity(path,record)
        require_seeded_protocol(record)
        validate_record(record,spec)
        key=(spec['trace_label'],spec['capacity_fraction'],spec['policy_label'],spec['rng_seed'])
        if key in records: raise ValueError('duplicate stochastic replicate')
        records[key]=record
    expected={(label,f,p,s) for label in INPUTS for f in FRACTIONS for p in STOCHASTIC for s in (42,43,44)}
    if set(records)!=expected: raise ValueError('three-seed stochastic public grid incomplete')
    identities={(r['spec']['binary_sha256'],r['spec']['seed_patch_sha256'],r['spec']['runner_sha256'],
                 r['spec']['configuration_manifest_sha256']) for r in records.values()}
    if len(identities)!=1: raise ValueError('stochastic replicates mix build/configuration identities')
    rows=[]
    for key in sorted(records):
        label,fraction,policy,seed=key;record=records[key];reference=primary[(label,fraction,'fifo')]
        if any(record[k]!=reference[k] for k in ('cache_size','unique_objects','n_req')) or record['spec']['trace_sha256']!=reference['spec']['trace_sha256']:
            raise ValueError('stochastic source differs from common trace/capacity')
        rows.append({'trace':label,'capacity_fraction':fraction,'policy':policy,'rng_seed':seed,
                     'run_id':record['run_id'],'requests':record['n_req'],'misses':record['n_miss'],
                     'miss_ratio':record['n_miss']/record['n_req'],
                     'reduction_from_fifo':reduction(reference['n_miss'],record['n_req'],record['n_miss']),
                     'trace_sha256':record['spec']['trace_sha256'],'binary_sha256':record['spec']['binary_sha256'],
                     'elapsed_seconds':record['elapsed_seconds'],'peak_rss_kib':record['peak_rss_kib']})
    table=root/'stochastic_seeds42_44.csv';write_table(table,rows)
    summaries=[]
    fig,axes=plt.subplots(2,2,figsize=(10,7),layout='constrained')
    for i,label in enumerate(INPUTS):
        for j,fraction in enumerate(FRACTIONS):
            ax=axes[i,j]
            for k,policy in enumerate(STOCHASTIC):
                selected=[r for r in rows if (r['trace'],r['capacity_fraction'],r['policy'])==(label,fraction,policy)]
                values=[r['reduction_from_fifo'] for r in selected];mean=sum(values)/3
                ax.errorbar(k,mean,yerr=[[max(0,mean-min(values))],[max(0,max(values)-mean)]],fmt='o',capsize=6,color=('#1766a3','#a86922','#8549a3')[k])
                summaries.append({'trace':label,'capacity_fraction':fraction,'policy':policy,'seed_count':3,
                                  'mean_misses':sum(r['misses'] for r in selected)/3,'mean_reduction':mean,
                                  'minimum_reduction':min(values),'maximum_reduction':max(values)})
            sieve=primary[(label,fraction,'sieve')];fifo=primary[(label,fraction,'fifo')]
            ax.axhline(reduction(fifo['n_miss'],sieve['n_req'],sieve['n_miss']),color='#278d41',linestyle='--',label='SIEVE deterministic')
            ax.axhline(0,color='black',linewidth=.7);ax.grid(axis='y',alpha=.2)
            ax.set_xticks(range(3),[LABELS[p] for p in STOCHASTIC]);ax.set_title(f'{label}, {fraction*100:g}% footprint')
            ax.set_ylabel('FIFO-normalized reduction');ax.legend(fontsize=8)
    fig.suptitle('Selected public stochastic methods: three controlled RNG streams')
    group_hash=sha256('\n'.join(sorted(r['run_id'] for r in rows)).encode()).hexdigest()[:12]
    fig.supxlabel('Same complete trace per panel; means and min/max seed ranges, not confidence intervals.\n'
                  'Seeds 42/43/44; controlled initialization/replay; negative reductions retained; two selected traces.\n'
                  f'Comparison set {group_hash}; per-run IDs and build hashes in source CSV; original paper RNG unverified.',fontsize=8)
    summary=root/'stochastic_seeds42_44_summary.csv';write_table(summary,summaries)
    return [table,summary,*export(fig,root,'stochastic_seeds42_44_reductions')]
