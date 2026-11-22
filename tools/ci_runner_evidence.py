"""Classify GitHub Actions job evidence; never infer RTL execution from a job status."""
def classify(jobs):
    if not isinstance(jobs, list):
        raise ValueError('jobs must be a list')
    result = {'total': len(jobs), 'completed_failure': 0, 'completed_cancelled': 0,
              'completed_success': 0, 'jobs_with_steps': 0, 'rtl_executed': False,
              'qualification': 'NOT_QUALIFIED'}
    for job in jobs:
        if not isinstance(job, dict):
            raise ValueError('job must be an object')
        if job.get('status') == 'completed' and job.get('conclusion') in ('failure', 'cancelled', 'success'):
            result['completed_' + job['conclusion']] += 1
        steps = job.get('steps') or []
        if not isinstance(steps, list):
            raise ValueError('steps must be a list or null')
        if steps:
            result['jobs_with_steps'] += 1
    return result
