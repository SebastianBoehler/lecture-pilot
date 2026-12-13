"""One local compile. Invoked with -I, a private cwd and an empty credential environment."""

from pathlib import Path
import os
import resource
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lecturepilot_latex_compiler.archive import extract_source_archive
from lecturepilot_latex_compiler.compiler import (
    TECTONIC_BUNDLE,
    _apply_process_limits,
    _resolve_main,
    _write_handout_wrapper,
    normalize_legacy_input_encodings,
    prepare_source_tree,
    replace_optional_visual_dependencies,
)
from lecturepilot_latex_compiler.limits import COMPILE_MEMORY_BYTES


def main():
    job = Path.cwd()
    source = job / "source"
    output = job / "output"
    output.mkdir()
    _apply_process_limits()
    if sys.platform == "linux":
        resource.setrlimit(
            resource.RLIMIT_AS, (COMPILE_MEMORY_BYTES, COMPILE_MEMORY_BYTES)
        )
    extract_source_archive(job / "source.zip", source)
    replace_optional_visual_dependencies(source)
    normalize_legacy_input_encodings(source)
    main_file = _resolve_main(source, sys.argv[1])
    prepare_source_tree(source, main_file)
    wrapper = _write_handout_wrapper(main_file)
    os.chdir(wrapper.parent)
    binary = str(job / "tectonic")
    os.execv(
        binary,
        [
            binary,
            "-X",
            "compile",
            "--untrusted",
            "--bundle",
            TECTONIC_BUNDLE,
            "--outdir",
            str(output),
            wrapper.name,
        ],
    )


if __name__ == "__main__":
    main()
