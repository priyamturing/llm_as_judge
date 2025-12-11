import datetime
from typing import Optional, Callable


def create_log_writer(log_file_path: Optional[str] = None) -> Callable[[str, str], None]:
    def write_log(message: str, level: str = "INFO") -> None:
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        log_entry = f"[{timestamp}] [{level}] {message}\n"
        print(message)
        if log_file_path:
            try:
                with open(log_file_path, "a") as f:
                    f.write(log_entry)
            except Exception as e:
                print(f"Failed to write log: {e}")
    
    return write_log





