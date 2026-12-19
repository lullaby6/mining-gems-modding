_listeners = {}


def on(event, fn, priority=0):
    """Register a callback for a generic game hook. Lower priority runs first."""
    bucket = _listeners.setdefault(event, [])
    bucket.append((priority, fn))
    bucket.sort(key=lambda pair: pair[0])
    return fn


def off(event, fn):
    bucket = _listeners.get(event)
    if not bucket:
        return
    _listeners[event] = [(p, f) for p, f in bucket if f is not fn]
    if not _listeners[event]:
        _listeners.pop(event, None)


def clear():
    _listeners.clear()


def has(event):
    return bool(_listeners.get(event))


def emit(event, *args, **kwargs):
    """Fire an event hook for all listeners."""
    bucket = _listeners.get(event)
    if not bucket:
        return
    for _, fn in tuple(bucket):
        fn(*args, **kwargs)


def modify(event, value, *args, **kwargs):
    """Run a pipeline of hooks that can transform and return a value."""
    bucket = _listeners.get(event)
    if not bucket:
        return value
    for _, fn in tuple(bucket):
        res = fn(value, *args, **kwargs)
        if res is not None:
            value = res
    return value
