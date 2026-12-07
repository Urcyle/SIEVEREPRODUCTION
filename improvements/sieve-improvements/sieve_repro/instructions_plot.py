"""Strict plots and source tables from completed matched instruction replays."""
import csv
from decimal import Decimal, ROUND_FLOOR
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import mean

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from .instructions import COMMIT, REGION, SCOPE, paired_difference, unique_json, validate_instruction_record
from .run import file_sha256, run_id


ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / 'config/instructions_study.json'
METHODS = ('nop', 'fifo', 'lru', 'sieve')
PLOTTED = METHODS[1:]
LABELS = {'fifo': 'FIFO', 'lru': 'LRU', 'sieve': 'SIEVE'}
STYLES = {'fifo': ('#2676af', '//', 'o'), 'lru': ('#cd7b28', '\\\\', 's'),
          'sieve': ('#278d41', '..', '^')}
SHA256 = re.compile(r'[0-9a-f]{64}\Z')
COUNTERS = ('cache_size', 'unique_objects', 'n_req', 'n_miss', 'n_req_byte', 'n_miss_byte')


def _configuration(study):
    config = json.loads(CONFIG_PATH.read_text(), object_pairs_hook=unique_json)
    if (config['artifact_commit'] != COMMIT or config['region'] != REGION or
            config['event_scope'] != SCOPE or config['methods'] != list(METHODS) or
            config['repetitions'] != 5 or config['capacity_fractions'] != [0.001, 0.1] or
            config['pilot']['label'] != 'instruction_smoke' or
            config['pilot']['capacity_fractions'] != [0.1]):
        raise ValueError('configuration differs from frozen instruction study protocol')
    paper = config['paper_scale']
    definitions = {'instruction_smoke': (
        {key: config['pilot'][key] for key in ('objects', 'requests', 'alpha', 'seed')}, (0.1,))}
    for alpha in paper['alpha_order']:
        label = f"instructions_paper_a{alpha:.1f}".replace('.', '_')
        definitions[label] = ({'objects': paper['objects'], 'requests': paper['requests'],
                               'alpha': alpha, 'seed': paper['seed']}, (0.001, 0.1))
    studies = {'pilot': ('instruction_smoke',), 'paper_all': tuple(
        sorted((key for key in definitions if key != 'instruction_smoke'),
               key=lambda key: definitions[key][0]['alpha']))}
    studies.update({label.removeprefix('instructions_'): (label,) for label in definitions
                    if label.startswith('instructions_paper_')})
    if study not in studies:
        raise ValueError('unknown instruction study')
    return config, definitions, studies[study]


def _require_protocol(spec, definitions, config, expected_hashes):
    workload, fractions = definitions[spec['trace_label']]
    fixed = {'family': 'matched-instructions-v1', 'artifact_commit': COMMIT,
             'region': REGION, 'event_scope': SCOPE, 'warmup_seconds': -1, 'threads': 1}
    if (any(spec.get(key) != value for key, value in fixed.items()) or
            type(spec.get('warmup_seconds')) is not int or type(spec.get('threads')) is not int or
            spec.get('ignore_object_size') is not True or spec.get('measure_instructions') is not True or
            spec.get('policy') not in METHODS or type(spec.get('repetition')) is not int or
            spec['repetition'] not in range(1, 6) or type(spec.get('cpu')) is not int or spec['cpu'] < 0 or
            type(spec.get('capacity_fraction')) not in (int, float) or spec['capacity_fraction'] not in fractions):
        raise ValueError('saved run differs from frozen instruction protocol')
    parameters = spec.get('workload_parameters')
    if (parameters != workload or
            any(type(parameters[key]) is not int for key in ('objects', 'requests', 'seed')) or
            type(parameters['alpha']) not in (int, float) or
            type(spec.get('expected_requests')) is not int or spec['expected_requests'] != workload['requests']):
        raise ValueError('saved workload differs from configuration parameters/request count')
    unique = spec.get('unique_objects')
    if type(unique) is not int or not 0 < unique <= min(workload['objects'], workload['requests']):
        raise ValueError('invalid observed workload footprint')
    capacity = int((Decimal(str(spec['capacity_fraction'])) * unique).to_integral_value(rounding=ROUND_FLOOR))
    if type(spec.get('capacity_objects')) is not int or spec['capacity_objects'] != capacity or capacity <= 0:
        raise ValueError('saved capacity is not floor(fraction × observed unique objects)')
    for field in ('trace_sha256', 'trace_raw_sha256', 'binary_sha256', *expected_hashes):
        if not isinstance(spec.get(field), str) or not SHA256.fullmatch(spec[field]):
            raise ValueError('saved protocol identity needs a complete SHA-256')
    if any(spec[field] != digest for field, digest in expected_hashes.items()):
        raise ValueError('saved configuration/runner/patch lineage differs from frozen protocol')
    if any(not isinstance(spec.get(field), str) or not spec[field] for field in ('trace_path', 'binary_path')):
        raise ValueError('saved protocol paths are missing')
    limit = config['limits'].get('child_address_space_limit_bytes')
    if limit is not None and (type(spec.get('address_space_limit_bytes')) is not int or
                              not 0 < spec['address_space_limit_bytes'] <= limit):
        raise ValueError('saved address-space limit differs from configuration protocol')


def _load_records(output_root, study):
    config, definitions, labels = _configuration(study)
    expected_hashes = {'configuration_manifest_sha256': file_sha256(CONFIG_PATH),
                       'runner_sha256': file_sha256(ROOT / 'sieve_repro/instructions.py'),
                       'patch_sha256': file_sha256(ROOT / 'patches/instructions.patch')}
    records = {}
    for path in sorted((output_root / 'runs').glob('*/complete.json')):
        record = json.loads(path.read_text(), object_pairs_hook=unique_json)
        spec = record.get('spec', {})
        if spec.get('trace_label') not in labels:
            continue
        _require_protocol(spec, definitions, config, expected_hashes)
        identity = run_id(spec)
        if record.get('run_id') != identity or path.parent.name != identity:
            raise ValueError('configuration hash differs from instruction run ID/directory')
        validate_instruction_record(record, spec)
        key = (spec['trace_label'], spec['capacity_fraction'], spec['policy'], spec['repetition'])
        if key in records:
            raise ValueError('duplicate saved instruction configuration')
        records[key] = record
    expected = {(label, fraction, policy, repetition)
                for label in labels for fraction in definitions[label][1]
                for policy in METHODS for repetition in range(1, 6)}
    if set(records) != expected:
        raise ValueError('instruction study grid incomplete: five repetitions × four methods required')
    common_fields = ('family', 'artifact_commit', 'binary_sha256', 'binary_path', 'patch_sha256',
                     'runner_sha256', 'configuration_manifest_sha256', 'cpu', 'region', 'event_scope',
                     'ignore_object_size', 'warmup_seconds', 'threads', 'measure_instructions',
                     'address_space_limit_bytes')
    lineages = {tuple(record['spec'].get(key) for key in common_fields)
                + (record['instruction_event']['source_commit'], record['instruction_event']['event'])
                for record in records.values()}
    if len(lineages) != 1:
        raise ValueError('instruction comparisons mix binary/CPU/source/protocol lineage')
    for label in labels:
        selected = [record for key, record in records.items() if key[0] == label]
        input_fields = ('trace_sha256', 'trace_raw_sha256', 'trace_path', 'unique_objects', 'expected_requests')
        identities = {tuple(record['spec'][key] for key in input_fields)
                      + (record['n_req'], record['unique_objects']) for record in selected}
        if len(identities) != 1:
            raise ValueError('input SHA/request count/footprint differs across capacities or methods')
        for fraction in definitions[label][1]:
            for policy in METHODS:
                repeated = [records[(label, fraction, policy, repetition)] for repetition in range(1, 6)]
                if len({tuple(record[key] for key in COUNTERS) for record in repeated}) != 1:
                    raise ValueError('exact counters/misses are not stable across execution repetitions')
                for record in repeated:
                    if (record['cache_size'] != record['spec']['capacity_objects'] or
                            record['n_req_byte'] != record['n_req'] or record['n_miss_byte'] != record['n_miss']):
                        raise ValueError('saved counters differ from object-unit protocol')
    # Pairing verifies the complete specification, including future protocol fields.
    for key, record in records.items():
        label, fraction, policy, repetition = key
        if policy != 'nop':
            paired_difference(record, records[(label, fraction, 'nop', repetition)])
    return records, definitions, labels


def _tables(records, definitions, labels):
    comparison = sha256('\n'.join(sorted(record['run_id'] for record in records.values())).encode()).hexdigest()
    raw, paired, summary = [], [], []
    for label in labels:
        workload, fractions = definitions[label]
        for fraction in fractions:
            for policy in METHODS:
                samples = []
                for repetition in range(1, 6):
                    record = records[(label, fraction, policy, repetition)]
                    spec, event = record['spec'], record['instruction_event']
                    shared = {'trace': label, 'objects': workload['objects'], 'requests': record['n_req'],
                              'alpha': workload['alpha'], 'generation_seed': workload['seed'],
                              'capacity_fraction': fraction, 'capacity_objects': record['cache_size'],
                              'unique_objects': record['unique_objects'], 'policy': policy,
                              'repetition': repetition, 'sample_count': 5, 'misses': record['n_miss'],
                              'requested_bytes_counter': record['n_req_byte'],
                              'missed_bytes_counter': record['n_miss_byte'],
                              'miss_ratio': record['n_miss'] / record['n_req'],
                              'comparison_set_sha256': comparison}
                    raw.append({**shared, 'run_id': record['run_id'],
                                'instructions': event['instructions'], 'hardware_instructions': event['instructions'],
                                'time_enabled_ns': event['time_enabled_ns'], 'time_running_ns': event['time_running_ns'],
                                'cpu': spec['cpu'], 'cpu_start': event['cpu_start'], 'cpu_end': event['cpu_end'],
                                'event': event['event'], 'event_scope': event['scope'], 'region': event['region'],
                                'source_commit': event['source_commit'], 'family': spec['family'],
                                'trace_sha256': spec['trace_sha256'], 'trace_raw_sha256': spec['trace_raw_sha256'],
                                'binary_sha256': spec['binary_sha256'], 'patch_sha256': spec['patch_sha256'],
                                'runner_sha256': spec['runner_sha256'],
                                'configuration_manifest_sha256': spec['configuration_manifest_sha256'],
                                'binary_path': spec['binary_path'], 'trace_path': spec['trace_path'],
                                'log_path': record['log'], 'log_sha256': record['log_sha256'],
                                'ignore_object_size': spec['ignore_object_size'], 'warmup_seconds': spec['warmup_seconds'],
                                'threads': spec['threads'], 'measure_instructions': spec['measure_instructions'],
                                'address_space_limit_bytes': spec.get('address_space_limit_bytes', ''),
                                'elapsed_seconds': record['elapsed_seconds'], 'peak_rss_kib': record['peak_rss_kib']})
                    if policy == 'nop':
                        continue
                    noop = records[(label, fraction, 'nop', repetition)]
                    difference, net = paired_difference(record, noop)
                    samples.append((difference, net))
                    paired.append({**shared, 'policy_run_id': record['run_id'], 'noop_run_id': noop['run_id'],
                                   'policy_instructions': event['instructions'],
                                   'noop_instructions': noop['instruction_event']['instructions'],
                                   'signed_instruction_difference': difference, 'net_instructions_per_request': net})
                if policy == 'nop':
                    continue
                differences, values = zip(*samples)
                summary.append({key: shared[key] for key in shared if key != 'repetition'} | {
                    'mean_signed_instruction_difference': mean(differences),
                    'minimum_signed_instruction_difference': min(differences),
                    'maximum_signed_instruction_difference': max(differences),
                    'mean_net_instructions_per_request': mean(values),
                    'minimum_net_instructions_per_request': min(values),
                    'maximum_net_instructions_per_request': max(values),
                    'policy_run_ids': ';'.join(records[(label, fraction, policy, r)]['run_id'] for r in range(1, 6)),
                    'noop_run_ids': ';'.join(records[(label, fraction, 'nop', r)]['run_id'] for r in range(1, 6))})
    return raw, paired, summary, comparison


def _write_table(path, rows):
    with path.open('w', newline='', encoding='utf-8') as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def _figure(summary, paired, definitions, labels, study, comparison):
    fractions = definitions[labels[0]][1]
    fig, axes = plt.subplots(1, len(fractions), figsize=(7 if study == 'pilot' else 12, 6.6), squeeze=False)
    width = 0.22
    for ax, fraction in zip(axes[0], fractions):
        for label_index, label in enumerate(labels):
            for policy_index, policy in enumerate(PLOTTED):
                row = next(row for row in summary if (row['trace'], row['capacity_fraction'], row['policy'])
                           == (label, fraction, policy))
                samples = [row['net_instructions_per_request'] for row in paired
                           if (row['trace'], row['capacity_fraction'], row['policy']) == (label, fraction, policy)]
                center = label_index + (policy_index - 1) * width
                color, hatch, marker = STYLES[policy]
                value = row['mean_net_instructions_per_request']
                ax.bar(center, value, width=width * 0.86, color=color, hatch=hatch,
                       edgecolor='#202020', linewidth=0.7, alpha=0.66, zorder=2)
                ax.errorbar(center, value, yerr=[[value - min(samples)], [max(samples) - value]],
                            fmt='none', color='#202020', capsize=4, linewidth=1.2, zorder=4)
                # Spread repeated identical measurements so all five samples remain visible.
                offsets = (-0.09, -0.045, 0, 0.045, 0.09)
                ax.scatter([center + offset for offset in offsets], samples,
                           s=14 if len(labels) > 1 else 27, marker=marker,
                           facecolor=color, edgecolor='#202020', linewidth=0.65, zorder=5)
        ax.set_xticks(range(len(labels)), [f"α={definitions[label][0]['alpha']:.1f}" for label in labels])
        ax.set_title(f'{fraction * 100:g}% of observed object footprint', fontsize=12)
        ax.set_ylabel('Net hardware instructions per request\n(policy − paired no-op) / exact N')
        ax.axhline(0, color='#202020', linewidth=0.8, zorder=3)
        ax.grid(axis='y', color='#b0b0b0', alpha=0.3, zorder=0)
        ax.spines[['top', 'right']].set_visible(False)
        values = [row['net_instructions_per_request'] for row in paired
                  if row['capacity_fraction'] == fraction]
        low, high = min(0, min(values)), max(0, max(values))
        padding = (high - low) * 0.07 if high != low else 0.05
        ax.set_ylim(low - padding, high + padding)
    handles = [Patch(facecolor=STYLES[p][0], hatch=STYLES[p][1], edgecolor='#202020', label=LABELS[p])
               for p in PLOTTED]
    handles.append(Line2D([0], [0], color='#202020', marker='o', linestyle='none',
                          label='Five samples; bars = mean; whiskers = min/max'))
    fig.legend(handles=handles, loc='upper center', bbox_to_anchor=(0.5, 0.92), ncol=4, fontsize=8)
    fig.suptitle('Matched hardware instruction replay: ' + ('smoke pilot' if study == 'pilot' else 'paper workload scale'),
                 fontsize=15, y=0.975)
    workload = definitions[labels[0]][0]
    footer = (f"N={workload['requests']:,} requests; M={workload['objects']:,} nominal objects; generation seed 42 (PCG64).\n"
              'Five execution repeats of the same input; cold object mode; min/max are not confidence intervals.\n'
              'C=floor(fraction × observed unique IDs); exact per-alpha C values are in the source CSV.\n'
              'CachyOS laptop; local user-thread replay loop; original paper host/region/RNG settings unresolved.\n'
              f'Comparison set {comparison[:16]}; full set hash and run IDs in source CSV.')
    fig.text(0.5, 0.025, footer, ha='center', va='bottom', fontsize=8, linespacing=1.45)
    fig.subplots_adjust(left=0.12 if study == 'pilot' else 0.085, right=0.98, top=0.82, bottom=0.27, wspace=0.28)
    return fig


def regenerate_instructions(output_root: Path, study: str):
    """Validate one full saved study, then export three CSVs and PNG/SVG/PDF."""
    output_root = Path(output_root)
    records, definitions, labels = _load_records(output_root, study)
    raw, paired, summary, comparison = _tables(records, definitions, labels)
    stem = f'instructions_{study}'
    paths = []
    for name, rows in (('source', raw), ('paired', paired), ('summary', summary)):
        path = output_root / f'{stem}_{name}.csv'
        _write_table(path, rows)
        paths.append(path)
    with matplotlib.rc_context({'svg.hashsalt': 'sieve-matched-instructions-v1', 'svg.fonttype': 'none'}):
        fig = _figure(summary, paired, definitions, labels, study, comparison)
        try:
            for extension in ('png', 'svg', 'pdf'):
                path = output_root / f'{stem}.{extension}'
                metadata = ({'Date': None} if extension == 'svg' else
                            {'CreationDate': None, 'ModDate': None} if extension == 'pdf' else {})
                fig.savefig(path, dpi=200, bbox_inches='tight', metadata=metadata)
                paths.append(path)
        finally:
            plt.close(fig)
    return paths
