from django.db import migrations
import html
import re

def convertExecutor(value):
  if "|" in value:
    return value
  idMatch=re.search(r'class="MBSIMENV_EXECUTOR_([^"]*)"', value)
  refMatch=re.search(r'href="([^"]*)"', value)
  text=re.sub(r"<[^>]*>", "", value)
  return "%s|%s|%s" % (
    html.unescape(idMatch.group(1)) if idMatch is not None else "",
    html.unescape(refMatch.group(1)) if refMatch is not None else "",
    html.unescape(text))

def convertExecutors(apps, schema_editor):
  Run=apps.get_model("builds", "Run")
  changed=[]
  for run in Run.objects.all().only("id", "executor").iterator():
    converted=convertExecutor(run.executor)
    if converted!=run.executor:
      run.executor=converted
      changed.append(run)
    if len(changed)>=1000:
      Run.objects.bulk_update(changed, ["executor"])
      changed=[]
  if changed:
    Run.objects.bulk_update(changed, ["executor"])

class Migration(migrations.Migration):

    dependencies = [
        ('builds', '0010_auto_20231201_0936'),
    ]

    operations = [
        migrations.RunPython(convertExecutors, migrations.RunPython.noop),
    ]
