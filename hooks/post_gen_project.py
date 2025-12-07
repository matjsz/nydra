import pathlib
import shutil


def main():
    root = pathlib.Path(".")
    env_example = root / ".env.example"
    env_file = root / ".env"
    if env_example.exists() and not env_file.exists():
        shutil.copy(env_example, env_file)


if __name__ == "__main__":
    main()
