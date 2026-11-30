"""routes_folders.py - search folders: 'My job search', 'Student job', 'A friend's internship'... Each keeps its own
websites, CVs, profile, results and marks; the AI model, keys and quotas are shared."""
from __future__ import annotations

import threading

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import sessionmaker

from .core import SCANNER, warm_regions
from jobfinder.store import (CVDocument, Job, OfferMark, Source, active_folder, create_folder, delete_folder,
                             folder_engine, folders, open_folder, rename_folder)

router = APIRouter(prefix="/api")


def _counts(fid: str) -> dict:
    with sessionmaker(bind=folder_engine(fid))() as s:
        return dict(sites=s.query(Source).count(), cvs=s.query(CVDocument).count(),
                    relevant=s.query(Job).filter(Job.status == "relevant").count(),
                    applied=s.query(OfferMark).filter(OfferMark.state == "applied").count())


@router.get("/folders")
def list_folders():
    act = active_folder()
    return {"active": act, "folders": [{**f, "active": f["id"] == act, **_counts(f["id"])} for f in folders()]}


def _idle():
    if SCANNER.running:
        raise HTTPException(409, "A search is running: wait for it to end (or stop it) before changing folders.")


class FolderIn(BaseModel):
    name: str
    copy_settings: bool = True  # the active folder's profile (keywords, offer types) and your details
    copy_websites: bool = True


@router.post("/folders")
def new_folder(body: FolderIn):
    """A new search folder, opened at once."""
    _idle()
    try:
        f = create_folder(body.name, copy_from=active_folder() if body.copy_settings or body.copy_websites else None,
                          copy_websites=body.copy_websites)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if not body.copy_settings:  # websites only: the new folder starts with the default profile
        from jobfinder.store import Setting
        with sessionmaker(bind=folder_engine(f["id"]))() as s:
            s.query(Setting).filter(Setting.key.in_(["profile", "applicant"])).delete(synchronize_session=False)
            s.commit()
    open_folder(f["id"])
    SCANNER.prog.reset()
    return list_folders()


@router.post("/folders/{fid}/open")
def open_(fid: str):
    _idle()
    try:
        open_folder(fid)
    except KeyError as e:
        raise HTTPException(404, str(e)) from e
    SCANNER.prog.reset()  # the progress shown is the folder's last search, not another folder's
    threading.Thread(target=warm_regions, daemon=True, name="regions").start()
    return list_folders()


class RenameIn(BaseModel):
    name: str


@router.put("/folders/{fid}")
def rename(fid: str, body: RenameIn):
    try:
        rename_folder(fid, body.name)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except KeyError as e:
        raise HTTPException(404, str(e)) from e
    return list_folders()


@router.delete("/folders/{fid}")
def remove(fid: str):
    """Deletes a folder and everything in it (websites, CVs list, results, marks, statistics)."""
    _idle()
    try:
        delete_folder(fid)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except KeyError as e:
        raise HTTPException(404, str(e)) from e
    SCANNER.prog.reset()
    return list_folders()
