import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from framewheel.montage import assemble
from framewheel.project import Project

project = Project()
project.open(Path(__file__).resolve().parent / 'project')
print(assemble(project))
