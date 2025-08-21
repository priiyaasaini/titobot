"""
Create placeholder icons for the browser extension
"""

from PIL import Image, ImageDraw, ImageFont
import os

def create_icon(size, filename):
    """Create a simple icon with the specified size"""
    # Create a new image with a gradient-like background
    img = Image.new('RGBA', (size, size), (102, 126, 234, 255))  # Blue color
    
    draw = ImageDraw.Draw(img)
    
    # Draw a simple shape (circle for now)
    padding = size // 8
    draw.ellipse(
        [padding, padding, size - padding, size - padding],
        fill=(255, 255, 255, 255),  # White circle
        outline=(118, 75, 162, 255),  # Purple outline
        width=max(1, size // 16)
    )
    
    # Add a lock symbol or "E" for Enterprise
    try:
        # Try to use a font
        font_size = size // 3
        font = ImageFont.truetype("arial.ttf", font_size)
    except:
        # Use default font if arial not available
        font = ImageFont.load_default()
    
    # Draw "E" in the center
    text = "E"
    bbox = draw.textbbox((0, 0), text, font=font)
    text_width = bbox[2] - bbox[0]
    text_height = bbox[3] - bbox[1]
    position = ((size - text_width) // 2, (size - text_height) // 2)
    draw.text(position, text, fill=(102, 126, 234, 255), font=font)
    
    # Save the image
    img.save(filename)
    print(f"Created {filename}")

# Create icons
if __name__ == "__main__":
    script_dir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(script_dir)
    
    create_icon(16, 'icon16.png')
    create_icon(48, 'icon48.png')
    create_icon(128, 'icon128.png')
    
    print("Icons created successfully!")