const SIZE = 256;

// Cắt ảnh thành hình vuông ở giữa rồi vẽ lại 256×256 dạng JPEG: chỉ vài chục KB thay vì ảnh nhiều MB, và việc
// vẽ lại làm mất thông tin của máy ảnh (vị trí, thiết bị) nằm trong file gốc.
export async function toAvatarBlob(file) {
  const bitmap = await createImageBitmap(file);
  const side = Math.min(bitmap.width, bitmap.height);
  const canvas = document.createElement('canvas');
  canvas.width = SIZE;
  canvas.height = SIZE;
  const context = canvas.getContext('2d');
  context.fillStyle = '#ffffff';
  context.fillRect(0, 0, SIZE, SIZE);
  context.drawImage(bitmap, (bitmap.width - side) / 2, (bitmap.height - side) / 2, side, side, 0, 0, SIZE, SIZE);
  bitmap.close();
  return new Promise((resolve, reject) => {
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error('Không đọc được ảnh'))), 'image/jpeg', 0.9);
  });
}
