import pytest

from lecturepilot.core.storage_layout import StorageLayout, StorageLayoutError, safe_id


@pytest.mark.parametrize("value", ["", "unit 1", "unit/1", "unit.1", "Unit-1", "a" * 121])
def test_storage_ids_cannot_alias_another_directory(tmp_path, value):
    with pytest.raises(StorageLayoutError):
        safe_id(value)
    with pytest.raises(StorageLayoutError):
        StorageLayout(tmp_path).user_lecture_root("owner", "course", value)


def test_storage_ids_are_preserved_exactly():
    for value in ("-unit-1-", "unit_1", "a" * 120):
        assert safe_id(value) == value
