import threading
import time

from brain.locks import ReadWriteLock


def test_readers_run_concurrently():
    lock = ReadWriteLock()
    first_in = threading.Event()
    second_in = threading.Event()
    release_first = threading.Event()

    def first():
        with lock.read():
            first_in.set()
            assert release_first.wait(5)

    def second():
        assert first_in.wait(5)
        with lock.read():
            second_in.set()

    threads = [threading.Thread(target=first), threading.Thread(target=second)]
    for thread in threads:
        thread.start()
    try:
        assert second_in.wait(2), "a second reader was blocked by an active reader"
    finally:
        release_first.set()
    for thread in threads:
        thread.join(5)
    assert not any(thread.is_alive() for thread in threads)


def test_writer_waits_for_active_readers():
    lock = ReadWriteLock()
    reader_in = threading.Event()
    writer_in = threading.Event()
    release_reader = threading.Event()

    def reader():
        with lock.read():
            reader_in.set()
            assert release_reader.wait(5)

    def writer():
        assert reader_in.wait(5)
        with lock:
            writer_in.set()

    threads = [threading.Thread(target=reader), threading.Thread(target=writer)]
    for thread in threads:
        thread.start()
    try:
        assert not writer_in.wait(0.2), "writer entered while a reader was active"
    finally:
        release_reader.set()
    assert writer_in.wait(2)
    for thread in threads:
        thread.join(5)
    assert not any(thread.is_alive() for thread in threads)


def test_read_lock_released_when_a_generator_closes_on_another_thread():
    lock = ReadWriteLock()

    def stream():
        with lock.read():
            yield "chunk"

    generator = stream()
    assert next(generator) == "chunk"
    errors = []

    def close():
        try:
            generator.close()
        except BaseException as exc:
            errors.append(exc)

    closer = threading.Thread(target=close)
    closer.start()
    closer.join(5)
    assert not closer.is_alive()
    assert errors == [], f"closing the read lock on another thread raised: {errors}"

    writer_in = threading.Event()

    def writer():
        with lock:
            writer_in.set()

    writer_thread = threading.Thread(target=writer, daemon=True)
    writer_thread.start()
    try:
        assert writer_in.wait(2), "a writer is blocked by a reader that finished on another thread"
    finally:
        writer_thread.join(5)
    assert not writer_thread.is_alive()


def test_waiting_writer_blocks_new_readers():
    lock = ReadWriteLock()
    reader_in = threading.Event()
    writer_waiting = threading.Event()
    writer_in = threading.Event()
    later_reader_in = threading.Event()
    release_reader = threading.Event()
    release_writer = threading.Event()

    def reader():
        with lock.read():
            reader_in.set()
            assert release_reader.wait(5)

    def writer():
        assert reader_in.wait(5)
        writer_waiting.set()
        with lock:
            writer_in.set()
            assert release_writer.wait(5)

    def later_reader():
        assert writer_waiting.wait(5)
        with lock.read():
            later_reader_in.set()

    threads = [threading.Thread(target=reader), threading.Thread(target=writer),
               threading.Thread(target=later_reader)]
    for thread in threads:
        thread.start()
    try:
        assert writer_waiting.wait(2)
        time.sleep(0.2)
        assert not later_reader_in.is_set(), "a new reader jumped ahead of a waiting writer"
        release_reader.set()
        assert writer_in.wait(2)
        assert not later_reader_in.is_set(), "a new reader entered while the writer held the lock"
        release_writer.set()
        assert later_reader_in.wait(2)
    finally:
        release_reader.set()
        release_writer.set()
        for thread in threads:
            thread.join(5)
    assert not any(thread.is_alive() for thread in threads)
