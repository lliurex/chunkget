"""Orchestration of the ``download`` command."""

import enum
import os
import re
import time
from pathlib import Path

from chunkget import config, events, hashing, http, manifest, state, storage
from chunkget.errors import (
    DestinationExistsError,
    GlobalHashMismatchError,
    RetriesExhaustedError,
    StateInvalidError,
    filesystem_errors,
)
from chunkget.i18n import _

# "scheme://": anything that looks like a URL is not a local path.
_URL_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")


def is_url(text):
    """True if ``text`` looks like a URL (``scheme://``), not a local path."""
    return _URL_RE.match(str(text)) is not None


def read_manifest(source, timeout, limiter=None):
    """Return ``(manifest, data)``: the validated manifest and, if it came
    from a URL, the bytes received (``None`` for a local file).

    A ``limiter`` limits the reading of a manifest that comes from a URL.
    """
    text = str(source)
    if is_url(text):
        http.validate_url(text)
        data = http.fetch_bytes(text, config.MAX_MANIFEST_BYTES, timeout, limiter)
        return manifest.load_manifest(data), data
    return manifest.load_manifest_file(source), None


def resolve_manifest(source, timeout=config.DEFAULT_TIMEOUT, limiter=None):
    """Return the validated manifest named by ``source``.

    ``source`` is a local path or an ``http(s)`` URL, told apart by its
    scheme. Any other URL scheme is a ``SourceError``. Nothing is written.
    """
    return read_manifest(source, timeout, limiter)[0]


def obtain_manifest(
    source,
    timeout=config.DEFAULT_TIMEOUT,
    manifest_file=None,
    overwrite_manifest=False,
    listener=None,
    limiter=None,
):
    """Resolve the manifest of a download, keeping a local copy of a remote one.

    A manifest read from a URL is validated, saved as a local file (see
    ``manifest.save_manifest``) and a ``ManifestSaved`` event is sent to
    ``listener``; the download goes on with the validated manifest in
    memory. A local manifest is used as it is and nothing is written. A
    ``limiter`` limits the reading of a manifest that comes from a URL.
    """
    loaded, data = read_manifest(source, timeout, limiter)
    if data is not None:
        path = manifest.save_manifest(data, manifest_file, overwrite_manifest)
        if listener is not None:
            listener(events.ManifestSaved(path=str(path)))
    return loaded


class Scenario(enum.Enum):
    """What to do with the destination and the state at the start (D14)."""

    NEW = "new"
    NEW_DISCARDING_STATE = "new_discarding_state"
    NEEDS_CONFIRMATION = "needs_confirmation"
    RESUME = "resume"
    INCONSISTENT = "inconsistent"


def decide_scenario(
    destination_size, state_exists, manifest_size, restart=False, overwrite=False
):
    """Decide how a download starts (table of D14). A pure function.

    ``destination_size`` is None if the destination does not exist.
    ``overwrite`` means the user already accepted replacing an existing
    destination; without it that case is ``NEEDS_CONFIRMATION``.
    """
    destination_exists = destination_size is not None
    if not destination_exists:
        return Scenario.NEW_DISCARDING_STATE if state_exists else Scenario.NEW
    if state_exists and not restart:
        if destination_size == manifest_size:
            return Scenario.RESUME
        return Scenario.INCONSISTENT
    # The destination exists and is going to be downloaded again.
    if not overwrite:
        return Scenario.NEEDS_CONFIRMATION
    return Scenario.NEW_DISCARDING_STATE if state_exists else Scenario.NEW


def _destination_size(destination):
    """Size of the destination, or None if it does not exist."""
    with filesystem_errors(destination):
        try:
            return os.path.getsize(destination)
        except FileNotFoundError:
            return None


def prepare_download(
    loaded, destination, state_dir, restart=False, overwrite=False, listener=None
):
    """Prepare the destination and the state of a download (D14).

    Returns the ``State`` to work with. The caller holds the download lock
    and has already created ``state_dir``. Depending on the scenario:

    - new: the destination is created and a state with every chunk pending.
    - new_discarding_state: the same, replacing the old state. If the
      destination is gone the state is stale and ``StaleStateDiscarded``
      is sent to ``listener``.
    - needs_confirmation: ``DestinationExistsError``, nothing is changed.
    - inconsistent: ``StateInvalidError``, nothing is changed.
    - resume: the saved state is loaded; the destination is left as it is.
    """
    key = state.state_key(loaded.global_hash, destination)
    state_exists = state.state_path(state_dir, key).exists()
    destination_size = _destination_size(destination)
    scenario = decide_scenario(
        destination_size,
        state_exists,
        loaded.size,
        restart=restart,
        overwrite=overwrite,
    )
    if scenario is Scenario.NEEDS_CONFIRMATION:
        raise DestinationExistsError(
            _("the destination {path} already exists").format(path=destination),
            path=destination,
        )
    if scenario is Scenario.INCONSISTENT:
        raise StateInvalidError(
            _(
                "the destination {path} does not match its saved state: "
                "use --restart to download it again"
            ).format(path=destination)
        )
    if scenario is Scenario.RESUME:
        return state.load_state(state_dir, loaded, destination)
    if (
        scenario is Scenario.NEW_DISCARDING_STATE
        and destination_size is None
        and listener is not None
    ):
        listener(events.StaleStateDiscarded(destination=str(destination)))
    # The destination is prepared first: with no space left no state is saved.
    storage.prepare_destination(destination, loaded.size)
    fresh = state.new_state(loaded, destination)
    state.save_state(fresh, state_dir)
    return fresh


class ChunkResult(enum.Enum):
    """Outcome of downloading one chunk."""

    CORRECT = "correct"
    BAD_HASH = "bad_hash"
    NETWORK_FAILURE = "network_failure"


def download_chunk(loaded, chunk, destination, timeout, limiter=None):
    """Download one chunk into its place in ``destination`` and verify it.

    A wrong hash or a transient network failure are results, not
    exceptions, so the caller can go on with the next chunk (RF9, D7).
    Fatal errors (``NetworkError``, ``ServerIncompatibleError``) are raised;
    an incompatible server is detected before any data is written. With a
    ``limiter`` the chunk is read at the rate it allows.
    """
    algorithm, _digest = hashing.parse_hash(chunk.hash)
    try:
        with http.open_range(
            loaded.url,
            chunk.start,
            chunk.end,
            timeout,
            total=loaded.size,
            limiter=limiter,
        ) as stream:
            found = storage.write_chunk(
                destination, chunk.start, stream, chunk.end - chunk.start, algorithm
            )
    except http.RetryableError:
        return ChunkResult.NETWORK_FAILURE
    if found != chunk.hash:
        return ChunkResult.BAD_HASH
    return ChunkResult.CORRECT


def run_pass(
    loaded, destination, current, state_dir, timeout, listener=None, limiter=None
):
    """Make one pass over the chunks that are not correct yet (D7).

    ``current`` is the ``State`` to update; it is saved after every chunk
    (RF9). A chunk with a wrong hash or a network failure becomes ``F`` and
    the pass goes on. After ``config.MAX_CONSECUTIVE_NETWORK_FAILURES``
    network failures in a row the pass ends early, leaving the chunks not
    tried as they were. Returns True if it ended early.
    """
    pending = [
        index
        for index, char in enumerate(current.chunk_states)
        if char != state.CORRECT
    ]
    if listener is not None:
        listener(events.PassStarted(pending=len(pending)))
    consecutive_failures = 0
    for index in pending:
        chunk = loaded.chunks[index]
        result = download_chunk(loaded, chunk, destination, timeout, limiter)
        if result is ChunkResult.CORRECT:
            consecutive_failures = 0
            state.set_chunk_state(current, index, state.CORRECT, state_dir)
            if listener is not None:
                listener(
                    events.ChunkDone(
                        index=index,
                        total=len(loaded.chunks),
                        bytes=chunk.end - chunk.start,
                    )
                )
            continue
        state.set_chunk_state(current, index, state.FAILED, state_dir)
        if result is ChunkResult.NETWORK_FAILURE:
            consecutive_failures += 1
            if consecutive_failures >= config.MAX_CONSECUTIVE_NETWORK_FAILURES:
                return True
    return False


def run_passes(
    loaded,
    destination,
    current,
    state_dir,
    timeout,
    max_retries,
    sleep=None,
    listener=None,
    limiter=None,
):
    """Run the first pass and then up to ``max_retries`` retry passes (RF10, D7).

    Each retry pass waits first (``sleep``, ``time.sleep`` by default; it is
    injectable so tests do not wait) and works on the chunks not correct yet.
    Raises ``RetriesExhaustedError`` if some are still not correct at the end;
    the state and the correct chunks are kept. A ``limiter`` is shared by all
    the passes.
    """
    if sleep is None:
        sleep = time.sleep
    run_pass(
        loaded, destination, current, state_dir, timeout, listener, limiter
    )
    for attempt in range(1, max_retries + 1):
        pending = _count_not_correct(current)
        if pending == 0:
            return
        sleep(config.retry_delay(attempt))
        if listener is not None:
            listener(
                events.RetryStarted(
                    attempt=attempt, max_retries=max_retries, pending=pending
                )
            )
        run_pass(
            loaded, destination, current, state_dir, timeout, listener, limiter
        )
    remaining = _count_not_correct(current)
    if remaining:
        raise RetriesExhaustedError(
            _(
                "download incomplete: {count} chunks still not downloaded after "
                "{retries} retry passes"
            ).format(count=remaining, retries=max_retries),
            remaining=remaining,
            retries=max_retries,
        )


def _count_not_correct(current):
    return len(current.chunk_states) - current.chunk_states.count(state.CORRECT)


def verify_global_hash(loaded, destination, current, state_dir, listener=None):
    """Check the whole file against the global hash of the manifest (RF11).

    Every chunk must be correct already (``ValueError`` otherwise: calling
    it earlier is a programming error). On success the state becomes
    ``completed``; on failure ``global_check_failed`` and
    ``GlobalHashMismatchError`` is raised. Nothing is deleted.
    """
    if any(char != state.CORRECT for char in current.chunk_states):
        raise ValueError(_("the global hash can only be checked when every chunk is correct"))
    algorithm, expected = hashing.parse_hash(loaded.global_hash)
    if listener is not None:
        listener(events.GlobalCheckStarted(algorithm=algorithm))
    with filesystem_errors(destination):
        found = hashing.hash_file(destination, algorithm)
    if found != expected:
        current.status = state.GLOBAL_CHECK_FAILED
        state.save_state(current, state_dir)
        raise GlobalHashMismatchError(
            _(
                "global validation failed: the file {path} does not match the "
                "manifest hash"
            ).format(path=destination)
        )
    current.status = state.COMPLETED
    state.save_state(current, state_dir)
    if listener is not None:
        listener(events.Finished(destination=str(destination)))


def download(
    source,
    destination=None,
    state_dir=None,
    timeout=config.DEFAULT_TIMEOUT,
    max_retries=config.DEFAULT_MAX_RETRIES,
    restart=False,
    overwrite=False,
    manifest_file=None,
    overwrite_manifest=False,
    sleep=None,
    listener=None,
    limiter=None,
):
    """Download the file described by the manifest ``source`` (RF6 to RF11).

    ``source`` is a local path or an ``http(s)`` URL. Returns the path of
    the destination. A download that was interrupted is resumed: only the
    chunks not verified yet are requested (RF8). The questions to the user
    are already answered in ``overwrite`` and ``overwrite_manifest``. A
    ``limiter`` limits the whole transfer: the manifest, if it comes from a
    URL, and the chunks.
    """
    loaded = obtain_manifest(
        source, timeout, manifest_file, overwrite_manifest, listener, limiter
    )
    return download_manifest(
        loaded,
        destination,
        state_dir,
        timeout,
        max_retries,
        restart,
        overwrite,
        sleep,
        listener,
        limiter,
    )


def download_manifest(
    loaded,
    destination=None,
    state_dir=None,
    timeout=config.DEFAULT_TIMEOUT,
    max_retries=config.DEFAULT_MAX_RETRIES,
    restart=False,
    overwrite=False,
    sleep=None,
    listener=None,
    limiter=None,
):
    """Download the file described by an already validated manifest.

    The second half of ``download``: it lets a caller that has to ask the
    user about the destination call it again without reading the manifest
    again. A caller that limits the rate passes the same ``limiter`` it gave
    to ``obtain_manifest``.
    """
    if destination is None:
        destination = config.default_destination(loaded.name)
    destination = Path(destination)
    directory = state.ensure_state_dir(state_dir)
    key = state.state_key(loaded.global_hash, destination)
    with state.lock_download(directory, key):
        current = prepare_download(
            loaded,
            destination,
            directory,
            restart=restart,
            overwrite=overwrite,
            listener=listener,
        )
        if listener is not None:
            listener(
                events.DownloadStarted(
                    name=loaded.name,
                    size=loaded.size,
                    done_bytes=sum(
                        chunk.end - chunk.start
                        for chunk, char in zip(loaded.chunks, current.chunk_states)
                        if char == state.CORRECT
                    ),
                )
            )
        run_passes(
            loaded,
            destination,
            current,
            directory,
            timeout,
            max_retries,
            sleep,
            listener,
            limiter,
        )
        verify_global_hash(loaded, destination, current, directory, listener)
    return destination
