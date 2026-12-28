# OpenGL Shading Language

This draft covers OpenGL compute shaders (`.comp`) and GLSL source
(`.glsl`). It follows GLSL 4.50 core and the [modified K&R layout](c.md)
used by Vesper Radeon.

## Source and names

Start a standalone shader with its `#version` directive. Declare extensions
needed by that shader with `#extension … : require` before the first
declaration. Put the [Execute copyright](../profiles/copyright.nildata)
after the directives so the compiler sees the requested dialect first.

Use four spaces per level, no tabs and same-line opening braces. Use
`snake_case` for project names and qualify helpers by operation, as in
`paint_gradient_distance`. Keep built-in names and `main` as GLSL defines them.

## Compute interfaces

Declare workgroup dimensions and storage buffer bindings explicitly.
Use `std430` for shader storage blocks shared with the host. Check field
offsets and array strides on both sides, particularly when a vector has
three components. State which invocation owns each output element so
adjacent workgroups cannot accidentally write the same pixel.
