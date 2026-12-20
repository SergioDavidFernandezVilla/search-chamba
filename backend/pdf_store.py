"""Publish a staged PDF while holding the database write transaction."""


def publish(db, staged, target):
    previous = target.read_bytes() if target.exists() else None
    staged.replace(target)
    try:
        db.commit()
    except BaseException:
        if previous is None:
            target.unlink(missing_ok=True)
        else:
            staged.write_bytes(previous)
            staged.replace(target)
        raise
