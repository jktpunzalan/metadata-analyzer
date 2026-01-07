# projects.py
import json
import os
from pathlib import Path
from typing import Dict, List, Optional

PROJECTS_CONFIG_FILE = 'projects.json'

class ProjectConfig:
    def __init__(self, name: str, source_type: str, config: Dict):
        self.name = name
        self.source_type = source_type  # 'csv', 'sqlite', 'xlsx'
        self.config = config

    def to_dict(self) -> Dict:
        return {
            'name': self.name,
            'source_type': self.source_type,
            'config': self.config
        }

    @classmethod
    def from_dict(cls, data: Dict) -> 'ProjectConfig':
        return cls(data['name'], data['source_type'], data['config'])


class ProjectManager:
    def __init__(self):
        self.projects: Dict[str, ProjectConfig] = {}
        self.load_projects()

    def load_projects(self):
        """Load projects from configuration file"""
        if os.path.exists(PROJECTS_CONFIG_FILE):
            try:
                with open(PROJECTS_CONFIG_FILE, 'r') as f:
                    data = json.load(f)
                    for project_data in data.get('projects', []):
                        project = ProjectConfig.from_dict(project_data)
                        self.projects[project.name] = project
            except Exception as e:
                print(f"Error loading projects: {e}")
        else:
            # Create default Synthea project
            self.create_default_projects()

    def save_projects(self):
        """Save projects to configuration file"""
        data = {
            'projects': [project.to_dict() for project in self.projects.values()]
        }
        with open(PROJECTS_CONFIG_FILE, 'w') as f:
            json.dump(data, f, indent=2)

    def create_default_projects(self):
        """Create default projects"""
        # Default Synthea CSV project
        synthea_config = ProjectConfig(
            name="synthea",
            source_type="csv",
            config={
                "path": "data/synthea",
                "description": "Synthea healthcare simulation data"
            }
        )
        self.projects["synthea"] = synthea_config
        self.save_projects()

    def add_project(self, name: str, source_type: str, config: Dict) -> bool:
        """Add a new project"""
        if name in self.projects:
            return False
        
        project = ProjectConfig(name, source_type, config)
        self.projects[name] = project
        self.save_projects()
        return True

    def get_project(self, name: str) -> Optional[ProjectConfig]:
        """Get a project by name"""
        return self.projects.get(name)

    def list_projects(self) -> List[Dict]:
        """List all projects"""
        return [project.to_dict() for project in self.projects.values()]

    def delete_project(self, name: str) -> bool:
        """Delete a project"""
        if name in self.projects:
            del self.projects[name]
            self.save_projects()
            return True
        return False

    def validate_project_config(self, source_type: str, config: Dict) -> tuple[bool, str]:
        """Validate project configuration"""
        if source_type == "csv":
            if "path" not in config:
                return False, "CSV projects require a 'path' in config"
            normalized, error = self._resolve_path(config["path"], expect_dir=True)
            if error:
                return False, error
            config["path"] = normalized
        elif source_type == "sqlite":
            if "database_path" not in config:
                return False, "SQLite projects require a 'database_path' in config"
            normalized, error = self._resolve_path(config["database_path"], expect_dir=False)
            if error:
                return False, error
            config["database_path"] = normalized
        elif source_type == "xlsx":
            if "file_path" not in config:
                return False, "XLSX projects require a 'file_path' in config"
            normalized, error = self._resolve_path(config["file_path"], expect_dir=False)
            if error:
                return False, error
            config["file_path"] = normalized
        else:
            return False, f"Unsupported source type: {source_type}"
        
        return True, ""

    def _resolve_path(self, raw_path: str, expect_dir: bool) -> tuple[str | None, str | None]:
        """Resolve paths relative to project root and validate existence"""
        if not raw_path:
            return None, "Path not provided"

        normalized = raw_path.strip().strip('"').strip("'").replace('\\', '/')
        if not normalized:
            return None, "Path not provided"

        base_dir = Path(__file__).resolve().parent
        path_obj = Path(normalized)

        candidates = []
        if path_obj.is_absolute():
            candidates.append(path_obj.resolve())
        else:
            candidates.append((base_dir / path_obj).resolve())
            if '/' not in normalized:
                candidates.append((base_dir / 'data' / normalized).resolve())

        resolved = None
        for candidate in candidates:
            try:
                candidate.relative_to(base_dir)
            except ValueError:
                continue

            if candidate.exists():
                resolved = candidate
                break

        if resolved is None:
            return None, f"Path does not exist: {raw_path}"

        if expect_dir and not resolved.is_dir():
            return None, f"Path must be a directory: {raw_path}"
        if not expect_dir and not resolved.is_file():
            return None, f"Path must be a file: {raw_path}"

        return str(resolved), None


# Global project manager instance
project_manager = ProjectManager()