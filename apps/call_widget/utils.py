"""Utility functions for the Combined Call Widget v3.0"""
import re
from typing import Optional


def normalize_phone(phone: str) -> str:
    """
    Normalize phone number from '5052642248' to '505-264-2248'.
    
    Args:
        phone: Phone number string (may contain dashes, spaces, etc.)
        
    Returns:
        Formatted phone number as xxx-xxx-xxxx
    """
    digits_only = ''.join(c for c in phone if c.isdigit())
    if len(digits_only) == 10:
        return f"{digits_only[0:3]}-{digits_only[3:6]}-{digits_only[6:10]}"
    elif len(digits_only) == 11 and digits_only.startswith('1'):
        # Handle 11-digit numbers (1 + area code + number), strip leading 1
        return normalize_phone(digits_only[1:])
    return phone


def validate_phone_number(phone: str) -> bool:
    """
    Validate phone number format.
    
    Args:
        phone: Phone number string to validate
        
    Returns:
        True if phone number is valid, False otherwise
    """
    # Accept both xxx-xxx-xxxx and 10 digits
    pattern = r'^(\d{3}-\d{3}-\d{4}|\d{10})$'
    return bool(re.match(pattern, phone))


def validate_extension(ext: str) -> bool:
    """
    Validate extension number.
    
    Args:
        ext: Extension string to validate
        
    Returns:
        True if extension is valid (3-4 digits), False otherwise
    """
    if not ext:
        return False
    # Clean extension (remove any prefix)
    clean_ext = ext.lstrip('25')
    return clean_ext.isdigit() and 3 <= len(clean_ext) <= 4


def extract_phone_from_text(text: str) -> Optional[str]:
    """
    Extract phone number from text using regex.
    
    Args:
        text: Text containing phone number
        
    Returns:
        Phone number in xxx-xxx-xxxx format if found, None otherwise
    """
    match = re.search(r'(\d{3}-\d{3}-\d{4})', text)
    if match:
        return match.group(1)
    return None


def clean_extension(extension: str) -> str:
    """
    Clean extension number by removing prefixes (2 or 5).
    
    Args:
        extension: Extension string (may have 2XXX or 5XXX format)
        
    Returns:
        Base extension number (3 digits)
    """
    return extension.lstrip('25')

