import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { BrandMark } from './BrandMark';

describe('BrandMark accessibility logic', () => {
  it('exposes an accessible image name when the mark is the only product label', () => {
    render(<BrandMark />);
    expect(screen.getByRole('img', { name: 'MedClarity mark' })).toBeInTheDocument();
  });

  it('hides the mark from assistive technology when adjacent text already names the product', () => {
    render(<BrandMark decorative />);
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
  });
});
