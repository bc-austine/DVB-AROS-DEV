"""Persistence for first-class research project records."""
from __future__ import annotations
import json
import sqlite3
from typing import Any
from dvbaros.domain.enums import ResearchProjectStatus
from dvbaros.domain.research_project import ResearchProject
from dvbaros.persistence.contracts import PersistenceSession
from dvbaros.persistence.database import Database
from dvbaros.persistence.errors import DuplicateRecordError, RecordNotFoundError

class ResearchProjectRepository:
    _COLUMNS=("id","title","summary","domain","status","owner_id","scope","created_at","updated_at","metadata")
    def __init__(self,database:Database)->None:
        self._database=database
    def _params(self,project:ResearchProject)->dict[str,Any]:
        data=project.model_dump(mode="json")
        data["metadata"]=json.dumps(data["metadata"],sort_keys=True)
        return {key:data[key] for key in self._COLUMNS}
    @staticmethod
    def _model(row:sqlite3.Row)->ResearchProject:
        data={key:row[key] for key in row.keys()}
        data["metadata"]=json.loads(data["metadata"])
        return ResearchProject.model_validate(data)
    def add(self,project:ResearchProject,*,connection:PersistenceSession|None=None)->ResearchProject:
        project=ResearchProject.model_validate(project.model_dump(mode="python"))
        sql=f"INSERT INTO research_projects ({', '.join(self._COLUMNS)}) VALUES ({', '.join(':'+x for x in self._COLUMNS)})"
        if connection is None:
            with self._database.transaction() as active:return self.add(project,connection=active)
        try: connection.execute(sql,self._params(project))
        except sqlite3.IntegrityError as exc: raise DuplicateRecordError(f"research project {project.id!r} already exists") from exc
        return project
    def get(self,project_id:str,*,connection:PersistenceSession|None=None)->ResearchProject|None:
        if connection is None:
            with self._database.transaction() as active:return self.get(project_id,connection=active)
        row=connection.execute("SELECT * FROM research_projects WHERE id=?",(project_id,)).fetchone()
        return self._model(row) if row is not None else None
    def get_or_raise(self,project_id:str,*,connection:PersistenceSession|None=None)->ResearchProject:
        project=self.get(project_id,connection=connection)
        if project is None:raise RecordNotFoundError(f"research project {project_id!r} not found")
        return project
    def list(self,*,status:ResearchProjectStatus|None=None,owner_id:str|None=None,domain:str|None=None,limit:int=100,offset:int=0,connection:PersistenceSession|None=None)->list[ResearchProject]:
        if limit<1 or offset<0:raise ValueError("limit must be positive and offset non-negative")
        clauses=[];params=[]
        if status is not None:clauses.append("status=?");params.append(status.value)
        if owner_id is not None:clauses.append("owner_id=?");params.append(owner_id)
        if domain is not None:clauses.append("domain=?");params.append(domain)
        sql="SELECT * FROM research_projects"
        if clauses:sql+=" WHERE "+" AND ".join(clauses)
        sql+=" ORDER BY created_at DESC,id ASC LIMIT ? OFFSET ?";params.extend([limit,offset])
        if connection is None:
            with self._database.transaction() as active:return self.list(status=status,owner_id=owner_id,domain=domain,limit=limit,offset=offset,connection=active)
        return [self._model(row) for row in connection.execute(sql,params).fetchall()]
    def status_counts(self, *, connection: PersistenceSession | None = None) -> dict[str, int]:
        """Return persisted project counts grouped by lifecycle status."""
        if connection is None:
            with self._database.transaction() as active:
                return self.status_counts(connection=active)
        rows = connection.execute(
            "SELECT status, COUNT(*) AS total FROM research_projects GROUP BY status"
        ).fetchall()
        return {str(row["status"]): int(row["total"]) for row in rows}

    def _write_update(self,project:ResearchProject,connection:PersistenceSession)->ResearchProject:
        assignments=", ".join(f"{key}=:{key}" for key in self._COLUMNS[1:])
        cursor=connection.execute(f"UPDATE research_projects SET {assignments} WHERE id=:id",self._params(project))
        if cursor.rowcount==0:raise RecordNotFoundError(f"research project {project.id!r} not found")
        return project
    def update(self,project:ResearchProject,*,connection:PersistenceSession|None=None)->ResearchProject:
        project=ResearchProject.model_validate(project.model_dump(mode="python"))
        if connection is None:
            with self._database.transaction() as active:return self.update(project,connection=active)
        current=self.get_or_raise(project.id,connection=connection)
        if current.status is not project.status:raise ValueError("project lifecycle changes must use ResearchProjectService.transition")
        protected=("title","summary","domain","owner_id","scope","metadata","created_at","id")
        if any(getattr(current,key)!=getattr(project,key) for key in protected):
            raise ValueError("project content changes must use a governed ResearchProjectService operation")
        return self._write_update(project,connection)
    def _update_governed(self,project:ResearchProject,*,connection:PersistenceSession)->ResearchProject:
        """Internal service-only write after approval and audit policy checks."""
        project=ResearchProject.model_validate(project.model_dump(mode="python"))
        return self._write_update(project,connection)
    def _update_lifecycle(self,project:ResearchProject,*,connection:PersistenceSession)->ResearchProject:
        project=ResearchProject.model_validate(project.model_dump(mode="python"))
        return self._write_update(project,connection)
