"""Run the PACT-Campus study from the command line.

    python -m pact.campus.run_study            # RQ1 (needs Groq or the cache) + RQ2-RQ5 + LLM agents
    python -m pact.campus.run_study --offline  # replay cached LLM replies only; skips anything uncached
    python -m pact.campus.run_study --only rq1 # one part: rq1, market (RQ2-RQ5), llm or robustness
    python -m pact.campus.run_study --only robustness  # RQ3-RQ5 again with real Alibaba GPU demand

Results go to .local/evaluations/campus-rq1.json, campus-study.json and campus-robustness.json, which the
console's Study results page reads.
"""
import argparse
import json
import os
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--only', choices=['rq1', 'market', 'llm', 'robustness'])
    parser.add_argument('--offline', action='store_true', help='use cached LLM replies only')
    parser.add_argument('--rq1-docs', type=int, default=40, help='held-out documents per RQ1 corpus (default 40)')
    args = parser.parse_args()
    if args.offline:
        os.environ['PACT_CAMPUS_OFFLINE'] = '1'
    from . import llm_client, study, study_spec
    started = time.time()
    if args.only in (None, 'rq1'):
        rq1 = study_spec.run_rq1(count=args.rq1_docs)
        rq1['model'] = llm_client.model_name()
        print('RQ1 written to', study.write('rq1', rq1))
    if args.only in (None, 'robustness'):
        study.robustness()
        print('Robustness check written to', study.OUT / 'campus-robustness.json')
    if args.only in (None, 'market', 'llm'):
        path = study.OUT / 'campus-study.json'
        previous = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        if args.only == 'llm':
            result = {**previous, 'llm_agents': study.llm_study()}
            study.write('study', result)
        else:
            result = study.run_all(include_llm=args.only is None)
            if args.only == 'market' and 'llm_agents' in previous:
                result['llm_agents'] = previous['llm_agents']
                study.write('study', result)
        print('Study written to', path)
    print('LLM calls', llm_client.stats, 'seconds', round(time.time() - started, 1))


if __name__ == '__main__':
    main()
