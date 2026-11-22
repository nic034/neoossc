"""Fail-closed classification of GitHub Actions job metadata.

Job metadata alone cannot prove RTL simulation or hardware qualification.
"""
VALID_CONCLUSIONS = {'success', 'failure', 'cancelled', 'skipped', 'timed_out', 'action_required', 'neutral', 'stale'}


def classify(jobs):
    if not isinstance(jobs, list):
        raise ValueError('jobs must be a list')
    result = {'total': len(jobs), 'completed_failure': 0, 'completed_cancelled': 0,
              'completed_success': 0, 'jobs_with_steps': 0, 'rtl_executed': False,
              'qualification': 'NOT_QUALIFIED'}
    for job in jobs:
        if not isinstance(job, dict):
            raise ValueError('job must be an object')
        status = job.get('status')
        conclusion = job.get('conclusion')
        if status not in ('queued', 'in_progress', 'waiting', 'pending', 'requested', 'completed'):
            raise ValueError('invalid job status')
        if status == 'completed':
            if conclusion not in VALID_CONCLUSIONS:
                raise ValueError('completed job missing/invalid conclusion')
            if conclusion in ('failure', 'cancelled', 'success'):
                result['completed_' + conclusion] += 1
        elif conclusion is not None:
            raise ValueError('unfinished job cannot have a conclusion')
        steps = job.get('steps')
        if steps is not None and not isinstance(steps, list):
            raise ValueError('steps must be a list or null')
        if steps:
            if any(not isinstance(step, dict) for step in steps):
                raise ValueError('step must be an object')
            result['jobs_with_steps'] += 1
    return result
