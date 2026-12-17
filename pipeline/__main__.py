import argparse
from .source import demo, verify_bundle
from .worker import watch, status

cli = argparse.ArgumentParser(description='Chicago road safety pipeline')
cli.add_argument('command', choices=['watch','status','verify','demo'])
cli.add_argument('kind', nargs='?', choices=['vehicles','people','duplicate','bad-schema','repair'])
opts = cli.parse_args()
if opts.command == 'watch':
    watch()
elif opts.command == 'status':
    status()
elif opts.command == 'verify':
    verify_bundle()
    print('All three files match the source manifest.')
elif not opts.kind:
    cli.error('Choose a demo case, e.g. demo people')
else:
    demo(opts.kind)
